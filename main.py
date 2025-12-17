from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
import json
import random
import string

app = FastAPI()

clients = {}  # user_id -> websocket

html = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>WebRTC LAN Call</title>
<style>
    body { font-family: sans-serif; padding: 20px; }
    .video-container { display: flex; gap: 20px; margin-top: 20px; }
    video { background: #000; border-radius: 8px; }
    ul { list-style: none; padding: 0; }
    li { margin: 5px 0; padding: 10px; background: #f0f0f0; display: flex; justify-content: space-between; align-items: center; width: 300px; }
    .modal { display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.5); justify-content: center; align-items: center; }
    .modal-content { background: white; padding: 20px; border-radius: 8px; text-align: center; }
    .btn-answer { background: #4CAF50; color: white; border: none; padding: 10px 20px; border-radius: 4px; margin: 5px; cursor: pointer; }
    .btn-reject { background: #f44336; color: white; border: none; padding: 10px 20px; border-radius: 4px; margin: 5px; cursor: pointer; }
</style>
</head>
<body>

<h3>📹 Video Call - My ID: <span id="my-id-display">Generating...</span></h3>

<p><b>Usuários conectados:</b></p>
<ul id="users"></ul>

<div class="video-container">
    <div>
        <p>Local</p>
        <video id="local" autoplay muted playsinline width="320" height="240"></video>
    </div>
    <div>
        <p>Remote</p>
        <video id="remote" autoplay playsinline width="320" height="240"></video>
    </div>
</div>

<!-- Incoming Call Modal -->
<div id="call-modal" class="modal">
    <div class="modal-content">
        <h3>Recebendo chamada de: <span id="caller-id">...</span></h3>
        <p>Deseja atender?</p>
        <button class="btn-answer" onclick="answerCall()">Atender</button>
        <button class="btn-reject" onclick="rejectCall()">Recusar</button>
    </div>
</div>

<script>
let ws;
let pc;
let stream;
let myId = Math.random().toString(36).substr(2, 9); // Generate ID client-side
let targetId;
let incomingOffer; // Store offer temporarily

document.getElementById("my-id-display").innerText = myId;

const config = {
    iceServers: [{ urls: "stun:stun.l.google.com:19302" }]
};

async function getMedia() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        alert("Erro: Câmera/Microfone bloqueados. Se estiver na LAN, use HTTPS ou configure 'Insecure origins treated as secure' no navegador.");
        console.error("navigator.mediaDevices is undefined. Secure context required (HTTPS or localhost).");
        return;
    }
    try {
        stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
        document.getElementById("local").srcObject = stream;
    } catch (err) {
        console.error("Error accessing media devices:", err);
        alert("Erro ao acessar câmera: " + err.message);
    }
}

function connectWS() {
    // Pass ID in query param
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(`${protocol}//${location.host}/ws?id=${myId}`);

    ws.onopen = () => {
        console.log("Connected to WebSocket");
    };

    ws.onmessage = async (e) => {
        const data = JSON.parse(e.data);

        if (data.type === "users") {
            updateUsers(data.users);
        }

        if (data.type === "offer") {
            // Show modal instead of auto-answering
            incomingOffer = data.offer;
            targetId = data.from;
            document.getElementById("caller-id").innerText = targetId;
            document.getElementById("call-modal").style.display = "flex";
        }

        if (data.type === "answer") {
            await pc.setRemoteDescription(new RTCSessionDescription(data.answer));
        }

        if (data.type === "ice") {
            if (pc) {
                await pc.addIceCandidate(new RTCIceCandidate(data.ice));
            }
        }
    };
}

function updateUsers(users) {
    const ul = document.getElementById("users");
    ul.innerHTML = "";

    users.forEach(id => {
        if (id !== myId) {
            const li = document.createElement("li");
            li.innerHTML = `<span>${id}</span> <button onclick='callUser("${id}")'>📞 Ligar</button>`;
            ul.appendChild(li);
        }
    });
}

async function answerCall() {
    document.getElementById("call-modal").style.display = "none";
    
    if(!stream) await getMedia();
    await createPeer();

    await pc.setRemoteDescription(new RTCSessionDescription(incomingOffer));
    const answer = await pc.createAnswer();
    await pc.setLocalDescription(answer);

    ws.send(JSON.stringify({
        type: "answer",
        to: targetId,
        answer: answer
    }));
}

function rejectCall() {
    document.getElementById("call-modal").style.display = "none";
    incomingOffer = null;
    targetId = null;
    // Optional: send specific reject message
}

async function createPeer() {
    if (pc) return; // Already created

    pc = new RTCPeerConnection(config);

    if (stream) {
        stream.getTracks().forEach(t => pc.addTrack(t, stream));
    }

    pc.ontrack = e => {
        console.log("Track received:", e.track.kind);
        const remoteVideo = document.getElementById("remote");
        remoteVideo.srcObject = e.streams[0];
        remoteVideo.onloadedmetadata = () => {
             console.log("Remote metadata loaded. Trying to play...");
             remoteVideo.play().catch(e => console.error("Error playing video:", e));
        };
    };

    pc.onicecandidate = e => {
        if (e.candidate && targetId) {
            ws.send(JSON.stringify({
                type: "ice",
                to: targetId,
                ice: e.candidate
            }));
        }
    };
}

async function callUser(id) {
    targetId = id;
    
    await getMedia();
    await createPeer();

    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);

    ws.send(JSON.stringify({
        type: "offer",
        to: targetId,
        offer: offer
    }));
}

window.onload = () => {
    connectWS();
};
</script>

</body>
</html>
"""

@app.get("/")
async def index():
    return HTMLResponse(html)

@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket, id: str = None):
    # If id is not provided in query (e.g. older client), we could generate it, 
    # but here we assume client sends it as per requirement.
    if not id:
        await ws.close(code=1003, reason="ID required")
        return

    await ws.accept()
    user_id = id
    clients[user_id] = ws
    print(f"User connected: {user_id}")

    # Helper to broadcast user list
    async def broadcast_users():
        user_list = list(clients.keys())
        message = json.dumps({
            "type": "users",
            "users": user_list
        })
        for c in clients.values():
            try:
                await c.send_text(message)
            except:
                pass # Handle disconnected clients gracefully in loop

    await broadcast_users()

    try:
        while True:
            msg = await ws.receive_text()
            data = json.loads(msg)
            
            # Simple signaling relay
            to = data.get("to")
            if to and to in clients:
                data["from"] = user_id # identity stamping
                await clients[to].send_text(json.dumps(data))
            
    except WebSocketDisconnect:
        print(f"User disconnected: {user_id}")
        if user_id in clients:
            del clients[user_id]
        await broadcast_users()
