from flask import Flask, send_from_directory, request, jsonify
from google import genai
from dotenv import load_dotenv
import sqlite3
import os
import random
import uuid
import time
import math

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
DB_PATH = os.path.join(BASE_DIR, "history.db")

load_dotenv(os.path.join(BASE_DIR, ".env"))

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY")
)

app = Flask(__name__, static_folder=None)


# ---------------- DATABASE ----------------

def connect_db():
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    return db


with connect_db() as db:
    db.execute("""
        CREATE TABLE IF NOT EXISTS calculations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            expression TEXT NOT NULL,
            result TEXT NOT NULL
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS training_stats (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            total INTEGER NOT NULL DEFAULT 0,
            correct INTEGER NOT NULL DEFAULT 0,
            streak INTEGER NOT NULL DEFAULT 0,
            level INTEGER NOT NULL DEFAULT 1
        )
    """)

    db.execute("""
        INSERT OR IGNORE INTO training_stats (id)
        VALUES (1)
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS math_questions (
            id TEXT PRIMARY KEY,
            question TEXT NOT NULL,
            answer INTEGER NOT NULL,
            mode TEXT NOT NULL,
            created REAL NOT NULL,
            answered INTEGER NOT NULL DEFAULT 0
        )
    """)


def save_history(expression, result):
    with connect_db() as db:
        db.execute(
            """
            INSERT INTO calculations (expression, result)
            VALUES (?, ?)
            """,
            (expression, str(result))
        )


def get_stats():
    with connect_db() as db:
        row = db.execute("""
            SELECT total, correct, streak, level
            FROM training_stats
            WHERE id = 1
        """).fetchone()

    stats = dict(row)

    stats["accuracy"] = (
        round(stats["correct"] / stats["total"] * 100, 1)
        if stats["total"] else 0
    )

    return stats


# ---------------- WEBSITE ----------------

@app.route("/")
def home():
    return send_from_directory(ROOT_DIR, "index.html")


@app.route("/style.css")
def css():
    return send_from_directory(ROOT_DIR, "style.css")


@app.route("/script.js")
def js():
    return send_from_directory(ROOT_DIR, "script.js")


# ---------------- NORMAL CALCULATOR ----------------

@app.route("/calculate", methods=["POST"])
def calculate():
    data = request.get_json(silent=True) or {}

    try:
        a = float(data["a"])
        b = float(data["b"])
        op = data["operation"]

        if not math.isfinite(a) or not math.isfinite(b):
            raise ValueError("Invalid number")

        if op == "+":
            result = a + b
        elif op == "-":
            result = a - b
        elif op == "*":
            result = a * b
        elif op == "/":
            if b == 0:
                return jsonify({
                    "error": "Cannot divide by zero."
                }), 400
            result = a / b
        else:
            return jsonify({
                "error": "Invalid operation."
            }), 400

        if not math.isfinite(result):
            raise ValueError("Result is too large")

        expression = f"{a:g} {op} {b:g}"
        result = f"{result:.12g}"

        save_history(expression, result)

        return jsonify({"result": result})

    except (ValueError, KeyError, TypeError, OverflowError):
        return jsonify({
            "error": "Invalid input."
        }), 400


# ---------------- GEMINI CALCULATOR ----------------

@app.route("/ai-calculate", methods=["POST"])
def ai_calculate():
    data = request.get_json(silent=True) or {}
    question = str(data.get("question", "")).strip()

    if not question:
        return jsonify({
            "error": "Enter a question first."
        }), 400

    if len(question) > 2000:
        return jsonify({
            "error": "Question is too long."
        }), 400

    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=(
                "You are a precise mathematical calculator. "
                "Identify every mathematical operation. "
                "Follow the correct order of operations. "
                "Never ignore square roots, powers, or percentages. "
                "For example, square root of 16 plus 25 "
                "means sqrt(16) + 25 = 29. "
                "Square root of (16 plus 25) means sqrt(41). "
                "Show a short calculation and final answer. "
                "Question: " + question
            )
        )

        result = response.text

        if not result:
            return jsonify({
                "error": "Gemini returned an empty response."
            }), 500

        save_history(question, result)

        return jsonify({"result": result})

    except Exception as error:
        print("GEMINI ERROR:", error)
        return jsonify({
            "error": "Gemini request failed. Check the terminal."
        }), 500


# ---------------- QUESTION GENERATOR ----------------

def generate_question(level):
    if level == 1:
        a = random.randint(1, 20)
        b = random.randint(1, 20)
        op = random.choice(["+", "-"])

    elif level == 2:
        a = random.randint(10, 99)
        b = random.randint(1, 30)
        op = random.choice(["+", "-"])

    elif level == 3:
        a = random.randint(2, 12)
        b = random.randint(2, 12)
        op = "*"

    elif level == 4:
        b = random.randint(2, 20)
        answer = random.randint(2, 20)
        a = b * answer
        op = "/"

    else:
        a = random.randint(2, 25)
        b = random.randint(2, 20)
        op = "*"

    if op == "+":
        answer = a + b
    elif op == "-":
        answer = a - b
    elif op == "*":
        answer = a * b
    else:
        answer = a // b

    symbol = {
        "+": "+",
        "-": "−",
        "*": "×",
        "/": "÷"
    }[op]

    return f"{a} {symbol} {b}", answer


# ---------------- TRAINING QUESTION ----------------

@app.route("/training/question", methods=["POST"])
def training_question():
    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "training")

    if mode not in ["training", "challenge"]:
        return jsonify({"error": "Invalid mode."}), 400

    stats = get_stats()
    level = stats["level"]

    question, answer = generate_question(level)
    question_id = str(uuid.uuid4())

    with connect_db() as db:
        db.execute("""
            INSERT INTO math_questions
            (id, question, answer, mode, created)
            VALUES (?, ?, ?, ?, ?)
        """, (
            question_id,
            question,
            answer,
            mode,
            time.time()
        ))

    return jsonify({
        "id": question_id,
        "question": question,
        "level": level,
        "mode": mode,
        "time_limit": 30 if mode == "challenge" else None
    })


# ---------------- CHECK ANSWER ----------------

@app.route("/training/answer", methods=["POST"])
def training_answer():
    data = request.get_json(silent=True) or {}

    question_id = data.get("id")
    raw_answer = str(data.get("answer", "")).strip()

    try:
        user_answer = int(raw_answer)
    except (ValueError, TypeError):
        return jsonify({
            "error": "Enter a whole number."
        }), 400

    with connect_db() as db:
        db.execute("BEGIN IMMEDIATE")

        row = db.execute("""
            SELECT * FROM math_questions WHERE id = ?
        """, (question_id,)).fetchone()

        if row is None:
            return jsonify({
                "error": "Question not found."
            }), 404

        if row["answered"]:
            return jsonify({
                "error": "Question already answered."
            }), 400

        expired = (
            row["mode"] == "challenge"
            and time.time() - row["created"] > 30
        )

        correct = (
            user_answer == row["answer"] and not expired
        )

        stats = db.execute("""
            SELECT * FROM training_stats WHERE id = 1
        """).fetchone()

        total = stats["total"] + 1
        correct_count = stats["correct"] + int(correct)
        streak = stats["streak"] + 1 if correct else 0
        level = stats["level"]

        # Increase difficulty after 3 correct answers.
        if correct and streak >= 3:
            level = min(5, level + 1)
            streak = 0

        # Reduce difficulty after an incorrect answer.
        if not correct:
            level = max(1, level - 1)

        db.execute("""
            UPDATE training_stats
            SET total = ?, correct = ?, streak = ?, level = ?
            WHERE id = 1
        """, (total, correct_count, streak, level))

        db.execute("""
            UPDATE math_questions
            SET answered = 1
            WHERE id = ?
        """, (question_id,))

    return jsonify({
        "correct": correct,
        "expired": expired,
        "answer": row["answer"],
        "stats": get_stats()
    })


# ---------------- TRAINING STATS ----------------

@app.route("/training/stats", methods=["GET"])
def training_stats():
    return jsonify(get_stats())


# ---------------- HISTORY ----------------

@app.route("/history", methods=["GET"])
def history():
    with connect_db() as db:
        rows = db.execute("""
            SELECT expression, result
            FROM calculations
            ORDER BY id DESC
        """).fetchall()

    return jsonify([
        {
            "expression": row["expression"],
            "result": row["result"]
        }
        for row in rows
    ])


@app.route("/history", methods=["DELETE"])
def clear_history():
    with connect_db() as db:
        db.execute("DELETE FROM calculations")

    return jsonify({"success": True})


if __name__ == "__main__":
    app.run(debug=True)