const $ = (id) => document.getElementById(id);

let mode = "normal";
let currentQuestion = null;
let timerInterval = null;
let busy = false;

let first = null;
let operation = null;
let input = "0";
let freshInput = false;


// ---------------- API HELPER ----------------

async function api(url, method = "GET", data = null) {
    const options = { method };

    if (data !== null) {
        options.headers = {
            "Content-Type": "application/json"
        };

        options.body = JSON.stringify(data);
    }

    const response = await fetch(url, options);
    const result = await response.json();

    if (!response.ok) {
        throw new Error(result.error || "Request failed.");
    }

    return result;
}


// ---------------- CALCULATOR ----------------

function updateDisplay() {
    $("display").textContent = input;
}

function resetCalculator() {
    first = null;
    operation = null;
    input = "0";
    freshInput = false;
    updateDisplay();
}

async function calculatorKey(key) {
    if (busy) return;

    if (key === "C") {
        resetCalculator();
        return;
    }

    if (key === "DEL") {
        input = input.slice(0, -1) || "0";
        updateDisplay();
        return;
    }

    if (/^[0-9.]$/.test(key)) {
        if (freshInput) {
            input = "0";
            freshInput = false;
        }

        if (key === "." && input.includes(".")) return;

        input = input === "0" && key !== "."
            ? key
            : input + key;

        updateDisplay();
        return;
    }

    if (["+", "-", "*", "/"].includes(key)) {
        first = Number(input);
        operation = key;
        freshInput = true;
        return;
    }

    if (key === "=" && first !== null && operation) {
        busy = true;

        try {
            const result = await api("/calculate", "POST", {
                a: first,
                b: Number(input),
                operation: operation
            });

            input = result.result;
            first = null;
            operation = null;
            freshInput = true;

            updateDisplay();
            await loadHistory();

        } catch (error) {
            $("display").textContent = error.message;
            first = null;
            operation = null;
            freshInput = true;

        } finally {
            busy = false;
        }
    }
}

document.querySelectorAll("[data-key]").forEach(button => {
    button.addEventListener("click", () => {
        calculatorKey(button.dataset.key);
    });
});


// ---------------- AI CALCULATOR ----------------

async function askGemini() {
    const question = $("smart-input").value.trim();

    if (!question) {
        $("smart-result").textContent = "Enter a question first.";
        return;
    }

    $("smart-result").textContent = "Thinking...";
    $("smart-btn").disabled = true;
    $("ai-btn").disabled = true;

    try {
        const result = await api("/ai-calculate", "POST", {
            question: question
        });

        $("smart-result").textContent = result.result;
        await loadHistory();

    } catch (error) {
        $("smart-result").textContent = error.message;

    } finally {
        $("smart-btn").disabled = false;
        $("ai-btn").disabled = false;
    }
}

$("smart-btn").addEventListener("click", askGemini);
$("ai-btn").addEventListener("click", askGemini);


// ---------------- HISTORY ----------------

async function loadHistory() {
    try {
        const history = await api("/history");
        const list = $("history-list");

        list.replaceChildren();

        if (history.length === 0) {
            list.textContent = "No calculations yet.";
            return;
        }

        history.forEach(item => {
            const div = document.createElement("div");

            div.className = "history-item";
            div.textContent =
                item.expression + "\nResult: " + item.result;

            list.appendChild(div);
        });

    } catch (error) {
        $("history-list").textContent = error.message;
    }
}

$("clear-history").addEventListener("click", async () => {
    if (!confirm("Clear all calculation history?")) return;

    try {
        await api("/history", "DELETE");
        await loadHistory();

    } catch (error) {
        alert(error.message);
    }
});


// ---------------- TRAINING STATS ----------------

function showStats(stats) {
    $("level").textContent = stats.level;
    $("accuracy").textContent = stats.accuracy + "%";
    $("total").textContent = stats.total;
    $("correct").textContent = stats.correct;
}

async function loadStats() {
    try {
        const stats = await api("/training/stats");
        showStats(stats);

    } catch (error) {
        $("training-feedback").textContent = error.message;
    }
}


// ---------------- TIMER ----------------

function stopTimer() {
    clearInterval(timerInterval);
    timerInterval = null;
}

function startTimer(seconds) {
    stopTimer();

    const deadline = Date.now() + seconds * 1000;

    $("timer").textContent = `Time left: ${seconds}s`;

    timerInterval = setInterval(() => {
        const remaining = Math.max(
            0,
            Math.ceil((deadline - Date.now()) / 1000)
        );

        $("timer").textContent = `Time left: ${remaining}s`;

        if (remaining <= 0) {
            stopTimer();
            submitAnswer(true);
        }
    }, 250);
}


// ---------------- NEW QUESTION ----------------

async function newQuestion() {
    if (busy || mode === "normal") return;

    busy = true;
    stopTimer();

    currentQuestion = null;
    $("new-question").disabled = true;
    $("submit-answer").disabled = true;
    $("training-feedback").textContent = "";
    $("answer-input").value = "";
    $("timer").textContent = "";

    try {
        const result = await api("/training/question", "POST", {
            mode: mode
        });

        currentQuestion = result;

        $("question").textContent = result.question + " = ?";
        $("level").textContent = result.level;
        $("submit-answer").disabled = false;
        $("answer-input").focus();

        if (mode === "challenge") {
            startTimer(result.time_limit);
        }

    } catch (error) {
        $("training-feedback").textContent = error.message;

    } finally {
        busy = false;
        $("new-question").disabled = false;
    }
}


// ---------------- SUBMIT ANSWER ----------------

async function submitAnswer(timedOut = false) {
    if (busy || !currentQuestion) return;

    const answer = $("answer-input").value.trim();

    if (!timedOut && answer === "") {
        $("training-feedback").textContent =
            "Enter your answer first.";
        return;
    }

    if (!timedOut && !Number.isInteger(Number(answer))) {
        $("training-feedback").textContent =
            "Enter a whole number.";
        return;
    }

    busy = true;
    stopTimer();

    $("submit-answer").disabled = true;
    $("new-question").disabled = true;

    try {
        const result = await api("/training/answer", "POST", {
            id: currentQuestion.id,
            answer: timedOut ? "0" : answer
        });

        if (timedOut || result.expired) {
            $("training-feedback").textContent =
                "Time is up! Correct answer: " + result.answer;

        } else if (result.correct) {
            $("training-feedback").textContent =
                "Correct! Well done.";

        } else {
            $("training-feedback").textContent =
                "Not quite. Correct answer: " + result.answer;
        }

        showStats(result.stats);
        currentQuestion = null;

    } catch (error) {
        $("training-feedback").textContent = error.message;

        if (mode === "training") {
            $("submit-answer").disabled = false;
        } else {
            currentQuestion = null;
        }

    } finally {
        busy = false;
        $("new-question").disabled = false;
    }
}

$("new-question").addEventListener("click", newQuestion);

$("submit-answer").addEventListener("click", () => {
    submitAnswer(false);
});

$("answer-input").addEventListener("keydown", event => {
    if (event.key === "Enter") {
        submitAnswer(false);
    }
});


// ---------------- MODE SWITCHING ----------------

function switchMode(newMode) {
    if (busy) return;

    stopTimer();
    currentQuestion = null;
    mode = newMode;

    document.querySelectorAll("[data-mode]").forEach(button => {
        button.classList.toggle(
            "active",
            button.dataset.mode === mode
        );
    });

    $("calculator").hidden = mode !== "normal";
    $("training-panel").hidden = mode === "normal";

    $("question").textContent = "Ready?";
    $("timer").textContent = "";
    $("training-feedback").textContent = "";
    $("answer-input").value = "";
    $("submit-answer").disabled = true;

    if (mode === "training") {
        $("training-title").textContent =
            "Mental Math Training";

        $("training-description").textContent =
            "Solve mentally. There is no time limit.";
    }

    if (mode === "challenge") {
        $("training-title").textContent =
            "Mental Math Challenge";

        $("training-description").textContent =
            "Solve the question within 30 seconds.";
    }

    loadStats();
}

document.querySelectorAll("[data-mode]").forEach(button => {
    button.addEventListener("click", () => {
        switchMode(button.dataset.mode);
    });
});


// ---------------- START WEBSITE ----------------

loadHistory();
loadStats();