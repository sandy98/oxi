let user = null;
let form = null;
let msgcontainer = null;
let usercontainer = null;
let msgtxt = null;
let msgcolor = null;
let dropzone = null;
let fileinput = null;
let attachbtn = null;
let ws = null;

// Keep raw file size <= 700 KB so base64 JSON stays comfortably under OxiServer's 1 MiB WS frame limit
const MAX_CHAT_FILE_BYTES = 700 * 1024;

const formatBytes = bytes => {
    if (!Number.isFinite(bytes) || bytes < 0) return "";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
};

const appendSystemNotice = text => {
    const entry = document.createElement("div");
    entry.className = "chat-entry";
    const span = document.createElement("span");
    span.style.color = "#b22222";
    span.style.fontStyle = "italic";
    span.textContent = text;
    entry.appendChild(span);
    msgcontainer.appendChild(entry);
    msgcontainer.scrollTop = msgcontainer.scrollHeight;
};

const appendTextMessage = msg => {
    const entry = document.createElement("div");
    entry.className = "chat-entry";

    const author = document.createElement("span");
    author.style.color = msg.color || "green";
    author.style.fontWeight = "600";
    author.textContent = msg.user || "Anonymous";

    const sep = document.createTextNode(":  ");

    const body = document.createElement("span");
    body.textContent = msg.message || "";

    entry.appendChild(author);
    entry.appendChild(sep);
    entry.appendChild(body);
    msgcontainer.appendChild(entry);
    msgcontainer.scrollTop = msgcontainer.scrollHeight;
};

const appendFileMessage = msg => {
    if (typeof msg.data !== "string" || !msg.data.startsWith("data:")) {
        return;
    }
    const entry = document.createElement("div");
    entry.className = "chat-entry";

    const author = document.createElement("span");
    author.style.color = msg.color || "green";
    author.style.fontWeight = "600";
    author.textContent = msg.user || "Anonymous";

    const label = document.createTextNode(" shared a file:");
    entry.appendChild(author);
    entry.appendChild(label);
    entry.appendChild(document.createElement("br"));

    const card = document.createElement("div");
    card.className = "chat-attachment";

    const mime = (msg.mime || "").toLowerCase();
    const filename = msg.filename || "attachment";

    if (mime.startsWith("image/")) {
        const img = document.createElement("img");
        img.src = msg.data;
        img.alt = filename;
        img.title = `Click to open ${filename} in a new tab`;
        img.addEventListener("click", () => {
            const win = window.open();
            if (win) {
                win.document.title = filename;
                const fullImg = win.document.createElement("img");
                fullImg.src = msg.data;
                fullImg.style.maxWidth = "100%";
                win.document.body.style.margin = "0";
                win.document.body.style.background = "#111";
                win.document.body.appendChild(fullImg);
            }
        });
        card.appendChild(img);
    } else if (mime.startsWith("audio/")) {
        const audio = document.createElement("audio");
        audio.controls = true;
        audio.src = msg.data;
        card.appendChild(audio);
    } else if (mime.startsWith("video/")) {
        const video = document.createElement("video");
        video.controls = true;
        video.src = msg.data;
        card.appendChild(video);
    }

    const link = document.createElement("a");
    link.href = msg.data;
    link.download = filename;
    link.textContent = `📎 ${filename}`;
    card.appendChild(link);

    if (typeof msg.size === "number") {
        const meta = document.createElement("span");
        meta.className = "chat-meta";
        meta.textContent = `(${formatBytes(msg.size)})`;
        card.appendChild(meta);
    }

    entry.appendChild(card);
    msgcontainer.appendChild(entry);
    msgcontainer.scrollTop = msgcontainer.scrollHeight;
};

const sendFile = file => {
    if (!file) return;
    if (!user) doLogin();
    if (!ws || ws.readyState !== ws.OPEN) {
        appendSystemNotice("WebSocket is not connected. Reconnecting...");
        doLogin();
        return;
    }
    if (file.size > MAX_CHAT_FILE_BYTES) {
        appendSystemNotice(
            `File "${file.name}" (${formatBytes(file.size)}) exceeds the ${formatBytes(MAX_CHAT_FILE_BYTES)} WebSocket chat limit.`
        );
        return;
    }
    const reader = new FileReader();
    reader.onload = () => {
        if (ws && ws.readyState === ws.OPEN) {
            ws.send(JSON.stringify({
                type: "chat.file",
                user: user,
                filename: file.name || "pasted-image.png",
                mime: file.type || "application/octet-stream",
                size: file.size,
                data: reader.result
            }));
        }
    };
    reader.onerror = () => {
        appendSystemNotice(`Could not read file "${file.name}".`);
    };
    reader.readAsDataURL(file);
};

const handleFiles = fileList => {
    if (!fileList || !fileList.length) return;
    Array.from(fileList).forEach(sendFile);
};

const sendmsg = ev => {
    ev.preventDefault();
    if (!user) doLogin();
    if (msgtxt.value.length) {
        if (ws && ws.readyState === ws.OPEN) {
            ws.send(JSON.stringify({ type: "chat.msg", user: user, message: msgtxt.value }));
            msgtxt.value = "";
        } else {
            alert("WebSocket closed.\nReloading chat room.");
            doLogin();
        }
    }
    return false;
};

const bindWebSocketHandlers = () => {
    ws.onopen = () => {
        console.log("WebSocket connected to server.");
        ws.send(JSON.stringify({ type: "register.user", user: user }));
    };

    ws.onmessage = ev => {
        const msg = JSON.parse(ev.data);
        if (msg.type === "register.user" || msg.type === "register.color") {
            msgcolor.value = msg.color ? msg.color : msgcolor.value;
            return;
        }
        if (msg.type === "users.list") {
            return updatelist(msg);
        }
        if (msg.type === "chat.msg") {
            appendTextMessage(msg);
            return;
        }
        if (msg.type === "chat.file") {
            appendFileMessage(msg);
            return;
        }
    };

    ws.onerror = () => {
        setTimeout(() => {
            alert("WebSocket error.\nReconnecting...");
            doLogin();
        }, 500);
    };
};

const doLogin = () => {
    if (!user || user.length < 2)
        user = prompt("Please enter your username");
    if (!user) return;
    const url = location.origin.replace(/^http/, "ws") + "/chat";
    console.log(`Connecting websocket to '${url}'`);
    ws = new WebSocket(url);
    bindWebSocketHandlers();
};

const updatelist = msg => {
    usercontainer.innerHTML = "";
    const users = msg.list || [];
    users.forEach(u => {
        const p = document.createElement("p");
        p.textContent = u;
        if (u === user) {
            p.style.fontWeight = "bold";
            p.style.color = "steelblue";
        }
        usercontainer.appendChild(p);
    });
};

const setupDragAndDrop = () => {
    let dragDepth = 0;

    // Prevent browser from opening dropped files outside the dropzone
    window.addEventListener("dragover", ev => ev.preventDefault());
    window.addEventListener("drop", ev => ev.preventDefault());

    dropzone.addEventListener("dragenter", ev => {
        ev.preventDefault();
        dragDepth += 1;
        dropzone.classList.add("drag-over");
    });

    dropzone.addEventListener("dragover", ev => {
        ev.preventDefault();
        if (ev.dataTransfer) {
            ev.dataTransfer.dropEffect = "copy";
        }
    });

    dropzone.addEventListener("dragleave", ev => {
        ev.preventDefault();
        dragDepth = Math.max(0, dragDepth - 1);
        if (dragDepth === 0) {
            dropzone.classList.remove("drag-over");
        }
    });

    dropzone.addEventListener("drop", ev => {
        ev.preventDefault();
        dragDepth = 0;
        dropzone.classList.remove("drag-over");

        const dt = ev.dataTransfer;
        if (!dt) return;

        if (dt.files && dt.files.length > 0) {
            handleFiles(dt.files);
            return;
        }

        // Also support dragging text/links into the chatroom
        const droppedText = dt.getData("text/plain");
        if (droppedText && droppedText.trim()) {
            msgtxt.value = msgtxt.value ? `${msgtxt.value} ${droppedText}` : droppedText;
            msgtxt.focus();
        }
    });

    // Attach button & hidden file picker
    attachbtn.addEventListener("click", () => fileinput.click());
    fileinput.addEventListener("change", () => {
        handleFiles(fileinput.files);
        fileinput.value = "";
    });

    // Clipboard image paste support (Ctrl+V)
    document.addEventListener("paste", ev => {
        const items = ev.clipboardData && ev.clipboardData.items;
        if (!items) return;
        for (const item of items) {
            if (item.kind === "file") {
                const file = item.getAsFile();
                if (file) {
                    ev.preventDefault();
                    sendFile(file);
                }
            }
        }
    });
};

const onload = () => {
    msgcontainer = document.querySelector("#msgcontainer");
    usercontainer = document.querySelector("#usercontainer");
    msgtxt = document.querySelector("#msgtxt");
    form = document.querySelector("form");
    msgcolor = document.querySelector("#msgcolor");
    dropzone = document.querySelector("#dropzone");
    fileinput = document.querySelector("#fileinput");
    attachbtn = document.querySelector("#attachbtn");

    form.addEventListener("submit", sendmsg);
    msgcolor.addEventListener("change", ev => {
        if (ws && ws.readyState === ws.OPEN) {
            ws.send(JSON.stringify({ type: "register.color", color: ev.target.value }));
        }
    });

    setupDragAndDrop();
    doLogin();
};

window.addEventListener("load", onload);
