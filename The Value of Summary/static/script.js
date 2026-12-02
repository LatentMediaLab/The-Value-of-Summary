
const BACK_KEY = "Tab";

const home = document.getElementById("home");
const inputScreen = document.getElementById("input-screen");
const resultScreen = document.getElementById("result-screen");

const materials = document.getElementById("materials");
const visitorInput = document.getElementById("visitor");
const result = document.getElementById("result");
const count = document.getElementById("count");
const hint = document.getElementById("hint");

let selectedNumber = null;
let materialButtons = [];
let analyzing = false;


function showScreen(screen) {
    document.querySelectorAll(".screen").forEach(element => {
        element.classList.remove("active");
    });
    screen.classList.add("active");
}


async function loadMaterials() {
    try {
        const response = await fetch("/api/materials");
        const numbers = await response.json();

        materials.innerHTML = "";

        numbers.forEach(number => {
            const button = document.createElement("button");
            button.className = "material";
            button.textContent = number;

            button.addEventListener("click", () => {
                selectedNumber = number;
                updateSelection();
                startInput();
            });

            materials.appendChild(button);
        });

        materialButtons = [...materials.children];

        if (numbers.length > 0) {
            selectedNumber = numbers[0];
            updateSelection();
        }

    } catch (error) {
        materials.textContent = "資料を読み込めませんでした。";
        console.error(error);
    }
}


function updateSelection() {
    materialButtons.forEach(button => {
        button.classList.toggle(
            "selected",
            Number(button.textContent) === selectedNumber
        );
    });
}


function moveSelection(step) {
    if (materialButtons.length === 0) return;

    const index = materialButtons.findIndex(
        button => Number(button.textContent) === selectedNumber
    );
    const next = (index + step + materialButtons.length) % materialButtons.length;

    selectedNumber = Number(materialButtons[next].textContent);
    updateSelection();
}


function startInput() {
    visitorInput.value = "";
    showScreen(inputScreen);
    visitorInput.focus();
}


async function analyze() {
    if (analyzing || !visitorInput.value.trim()) return;

    analyzing = true;
    result.textContent = "判定中...";
    count.textContent = "";
    hint.classList.remove("visible");
    showScreen(resultScreen);

    try {
        const response = await fetch("/api/analyze", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                number: selectedNumber,
                visitor: visitorInput.value
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "判定に失敗しました。");
        }

        showResult(data.segments);

    } catch (error) {
        result.textContent = "エラー：" + error.message;
        analyzing = false;
        hint.classList.add("visible");
    }
}


function sleep(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}


function tweenCount(from, amount, duration, total) {
    return new Promise(resolve => {
        const start = performance.now();

        function frame(now) {
            const progress = Math.min((now - start) / duration, 1);
            count.textContent = `${Math.round(from - amount * progress)} / ${total}`;

            if (progress < 1) {
                requestAnimationFrame(frame);
            } else {
                resolve();
            }
        }

        requestAnimationFrame(frame);
    });
}


async function showResult(segments) {
    result.innerHTML = "";

    const markedChunks = [];
    let total = 0;


    segments.forEach(segment => {
        const chars = Array.from(segment.text);

        total += chars.length;

        if (segment.marked) {
            const chunk = document.createElement("span");
            chunk.className = "marked-chunk";

            chars.forEach((character, index) => {
                const charSpan = document.createElement("span");
                charSpan.className = "char";
                charSpan.style.setProperty("--i", index);
                charSpan.textContent = character;
                chunk.appendChild(charSpan);
            });

            result.appendChild(chunk);
            markedChunks.push(chunk);
        } else {
            result.appendChild(document.createTextNode(segment.text));
        }
    });

    let remaining = total;
    count.textContent = `${remaining} / ${total}`;


    const waitTime = 2000;          
    const lineDuration = 2500;      
    const eraseDuration = 2500;    
    const chunkInterval = 500;     
    const strikeChar = 300;        
    const eraseChar = 900;          
    const quietDelay = 3000;       
    const revealDuration = 2000;    
    const revealChar = 800;        
    const revealHold = 6000;        

    await sleep(waitTime);

    for (const chunk of markedChunks) {
        const length = chunk.children.length;


        const strikeStep = length > 1 ? (lineDuration - strikeChar) / (length - 1) : 0;
        const eraseStep = length > 1 ? (eraseDuration - eraseChar) / (length - 1) : 0;

        chunk.style.setProperty("--strike-char", `${strikeChar}ms`);
        chunk.style.setProperty("--strike-step", `${strikeStep}ms`);
        chunk.style.setProperty("--erase-char", `${eraseChar}ms`);
        chunk.style.setProperty("--erase-step", `${eraseStep}ms`);

        
        chunk.classList.add("line-drawn");
        await sleep(lineDuration);

        
        chunk.classList.add("erasing");
        await tweenCount(remaining, length, eraseDuration, total);

        remaining -= length;
        count.textContent = `${remaining} / ${total}`;

        await sleep(chunkInterval);
    }


    await sleep(quietDelay);


    for (const chunk of markedChunks) {
        const length = chunk.children.length;
        const revealStep = length > 1 ? (revealDuration - revealChar) / (length - 1) : 0;

        chunk.style.setProperty("--reveal-char", `${revealChar}ms`);
        chunk.style.setProperty("--reveal-step", `${revealStep}ms`);
        chunk.classList.add("revealed");
    }


    await sleep(revealDuration + revealHold);

    analyzing = false;
    hint.classList.add("visible");
}


document.addEventListener("keydown", event => {


    if (event.key === BACK_KEY && !event.isComposing && !analyzing) {
        if (inputScreen.classList.contains("active") || resultScreen.classList.contains("active")) {
            event.preventDefault();
            showScreen(home);
            return;
        }
    }

    if (home.classList.contains("active")) {

        if (event.key === "ArrowRight" || event.key === "ArrowDown") {
            event.preventDefault();
            moveSelection(1);
        }

        if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
            event.preventDefault();
            moveSelection(-1);
        }

        if (event.key === "Enter" && selectedNumber !== null) {
            event.preventDefault();
            startInput();
        }

    } else if (resultScreen.classList.contains("active")) {

        if (event.key === "Enter" && !analyzing) {
            event.preventDefault();
            showScreen(home);
        }
    }
});


visitorInput.addEventListener("beforeinput", event => {

    if (event.inputType !== "insertLineBreak") return;

    const start = visitorInput.selectionStart;
    const end = visitorInput.selectionEnd;

    const currentLineBefore = visitorInput.value.slice(0, start).split("\n").pop();
    const currentLineAfter = visitorInput.value.slice(end).split("\n")[0];


    if (currentLineBefore.trim() === "" && currentLineAfter.trim() === "") {
        event.preventDefault();
        analyze();
    }
});



loadMaterials();