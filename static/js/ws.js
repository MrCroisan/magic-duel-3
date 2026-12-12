export class GameWebSocket {
  constructor({ onOpen, onClose, onMessage }) {
    this.onOpen = onOpen;
    this.onClose = onClose;
    this.onMessage = onMessage;
    this.socket = null;
    this.pingInterval = null;
    this.manualClose = false;
  }

  connect(token) {
    this.disconnect();
    this.manualClose = false;

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${protocol}//${window.location.host}/ws/game?token=${encodeURIComponent(token)}`;
    this.socket = new WebSocket(url);

    this.socket.addEventListener("open", () => {
      this.startPing();
      if (this.onOpen) this.onOpen();
    });

    this.socket.addEventListener("message", (event) => {
      try {
        const data = JSON.parse(event.data);
        if (this.onMessage) this.onMessage(data);
      } catch (err) {
        console.error("WS parse error:", err);
      }
    });

    this.socket.addEventListener("close", (event) => {
      this.stopPing();
      if (this.onClose) this.onClose(event, this.manualClose);
    });
  }

  send(payload) {
    if (this.socket && this.socket.readyState === WebSocket.OPEN) {
      this.socket.send(JSON.stringify(payload));
      return true;
    }
    return false;
  }

  startPing() {
    this.stopPing();
    this.pingInterval = window.setInterval(() => {
      this.send({ type: "ping" });
    }, 15000);
  }

  stopPing() {
    if (this.pingInterval !== null) {
      window.clearInterval(this.pingInterval);
      this.pingInterval = null;
    }
  }

  disconnect() {
    this.manualClose = true;
    this.stopPing();
    if (this.socket) {
      try {
        this.socket.close();
      } catch {
      }
      this.socket = null;
    }
  }
}