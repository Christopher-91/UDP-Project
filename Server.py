import binascii
import os
import queue
import random
import socket
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

from udp_protocol import decode_bytes, make_packet, parse_packet


class UDPServerApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("UDP Server - Multi Client Dashboard")
        self.root.minsize(920, 680)

        self.sock = None
        self.running = False
        self.drop_rate = 0.0
        self.clients = {}
        self.sensor_readings = {}
        self.transfers = {}
        self.lock = threading.Lock()
        self.ui_queue = queue.Queue()
        self.received_packets = 0
        self.dropped_packets = 0
        self.saved_files = 0
        self.received_dir = Path(__file__).resolve().parent / "received_files"

        self.build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(100, self.drain_ui_queue)
        self.start_server()

    def build_ui(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        main = ttk.Frame(self.root, padding=12)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)

        controls = ttk.LabelFrame(main, text="Server Controls", padding=10)
        controls.grid(row=0, column=0, sticky="ew")
        for column in range(7):
            controls.columnconfigure(column, weight=1)

        self.host_var = tk.StringVar(value="0.0.0.0")
        self.port_var = tk.StringVar(value="9999")
        ttk.Label(controls, text="Bind").grid(row=0, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.host_var, width=14).grid(row=0, column=1, sticky="ew", padx=(6, 12))
        ttk.Label(controls, text="Port").grid(row=0, column=2, sticky="w")
        ttk.Entry(controls, textvariable=self.port_var, width=8).grid(row=0, column=3, sticky="ew", padx=(6, 12))

        self.start_button = ttk.Button(controls, text="Start", command=self.start_server)
        self.start_button.grid(row=0, column=4, sticky="ew", padx=(0, 6))
        self.stop_button = ttk.Button(controls, text="Stop", command=self.stop_server, state="disabled")
        self.stop_button.grid(row=0, column=5, sticky="ew", padx=(0, 6))
        self.status_var = tk.StringVar(value="Stopped")
        ttk.Label(controls, textvariable=self.status_var).grid(row=0, column=6, sticky="e")

        loss = ttk.LabelFrame(main, text="UDP Packet Loss Simulation", padding=10)
        loss.grid(row=1, column=0, sticky="ew", pady=(10, 10))
        loss.columnconfigure(1, weight=1)
        self.loss_label_var = tk.StringVar(value="Incoming drop rate: 0%")
        ttk.Label(loss, textvariable=self.loss_label_var).grid(row=0, column=0, sticky="w", padx=(0, 12))
        self.loss_scale = ttk.Scale(loss, from_=0, to=70, command=self.update_loss_rate)
        self.loss_scale.grid(row=0, column=1, sticky="ew")

        body = ttk.Frame(main)
        body.grid(row=2, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=3)
        body.rowconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)

        clients_frame = ttk.LabelFrame(body, text="Connected Clients", padding=10)
        clients_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        clients_frame.rowconfigure(0, weight=1)
        clients_frame.columnconfigure(0, weight=1)
        self.clients_list = tk.Listbox(clients_frame, height=10)
        self.clients_list.grid(row=0, column=0, sticky="nsew")

        sensor_frame = ttk.LabelFrame(body, text="Live Sensor Readings", padding=10)
        sensor_frame.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(10, 0))
        sensor_frame.rowconfigure(0, weight=1)
        sensor_frame.columnconfigure(0, weight=1)
        columns = ("client", "temperature", "humidity", "distance", "updated")
        self.sensor_table = ttk.Treeview(sensor_frame, columns=columns, show="headings", height=8)
        self.sensor_table.heading("client", text="Client")
        self.sensor_table.heading("temperature", text="Temperature (C)")
        self.sensor_table.heading("humidity", text="Humidity (%)")
        self.sensor_table.heading("distance", text="Distance (cm)")
        self.sensor_table.heading("updated", text="Last Update")
        self.sensor_table.column("client", width=180)
        self.sensor_table.column("temperature", width=130, anchor="center")
        self.sensor_table.column("humidity", width=110, anchor="center")
        self.sensor_table.column("distance", width=110, anchor="center")
        self.sensor_table.column("updated", width=110, anchor="center")
        self.sensor_table.grid(row=0, column=0, sticky="nsew")

        log_frame = ttk.LabelFrame(body, text="Server Log", padding=10)
        log_frame.grid(row=0, column=1, sticky="nsew")
        log_frame.rowconfigure(0, weight=1)
        log_frame.columnconfigure(0, weight=1)
        self.log_box = scrolledtext.ScrolledText(log_frame, height=18, state="disabled", wrap="word")
        self.log_box.grid(row=0, column=0, sticky="nsew")

        self.stats_var = tk.StringVar(value="Received: 0 | Dropped: 0 | Clients: 0 | Files saved: 0")
        ttk.Label(main, textvariable=self.stats_var).grid(row=3, column=0, sticky="ew", pady=(10, 0))

    def run(self):
        self.root.mainloop()

    def update_loss_rate(self, value):
        self.drop_rate = float(value)
        self.loss_label_var.set(f"Incoming drop rate: {self.drop_rate:.0f}%")

    def start_server(self):
        if self.running:
            return

        try:
            host = self.host_var.get().strip() or "0.0.0.0"
            port = int(self.port_var.get())
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.bind((host, port))
            self.sock.settimeout(0.4)
        except OSError as exc:
            messagebox.showerror("Server error", str(exc))
            return
        except ValueError:
            messagebox.showerror("Server error", "Port must be a number.")
            return

        self.running = True
        threading.Thread(target=self.receive_loop, daemon=True).start()
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status_var.set(f"Running on {host}:{port}")
        self.log(f"UDP server is running on {host}:{port}.")

    def stop_server(self):
        if not self.running:
            return

        self.running = False
        if self.sock:
            self.sock.close()
            self.sock = None

        with self.lock:
            self.clients.clear()
            self.sensor_readings.clear()
            self.transfers.clear()

        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.status_var.set("Stopped")
        self.log("UDP server stopped.")
        self.ui_queue.put(("redraw",))

    def close(self):
        self.stop_server()
        self.root.destroy()

    def receive_loop(self):
        while self.running and self.sock:
            try:
                data, addr = self.sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break

            if random.random() < self.drop_rate / 100:
                self.dropped_packets += 1
                self.log(f"[DROP] Simulated incoming loss from {addr[0]}:{addr[1]}.")
                self.ui_queue.put(("stats",))
                continue

            self.received_packets += 1
            self.ui_queue.put(("stats",))
            try:
                packet = parse_packet(data)
            except (UnicodeDecodeError, ValueError) as exc:
                self.log(f"Unreadable packet from {addr[0]}:{addr[1]}: {exc}")
                continue

            self.handle_packet(packet, addr)

    def handle_packet(self, packet, addr):
        packet_type = packet.get("type")
        username = packet.get("username") or self.addr_label(addr)
        client_id = packet.get("client_id", "")
        self.remember_client(addr, username, client_id)

        if packet_type == "register":
            self.log(f"{username} joined from {self.addr_label(addr)}.")
            self.send_to(addr, "server_event", message=f"Welcome {username}.")
            self.broadcast("server_event", message=f"{username} joined.", exclude=addr)
        elif packet_type == "chat":
            message = packet.get("message", "")
            self.log(f"[{username}] {message}")
            self.broadcast("chat", username=username, message=message, client_id=client_id)
        elif packet_type == "sensor":
            self.record_sensor(addr, username, packet)
        elif packet_type == "file_start":
            self.start_file_transfer(addr, username, packet)
        elif packet_type == "file_chunk":
            self.receive_file_chunk(addr, username, packet)
        elif packet_type == "file_end":
            self.finish_file_transfer(addr, username, packet)
        elif packet_type == "exit":
            self.remove_client(addr, username)
        else:
            self.log(f"Unknown packet type from {username}: {packet_type}")

        self.ui_queue.put(("redraw",))

    def remember_client(self, addr, username, client_id):
        with self.lock:
            self.clients[addr] = {
                "username": username,
                "client_id": client_id,
                "last_seen": time.time(),
            }

    def remove_client(self, addr, username):
        with self.lock:
            self.clients.pop(addr, None)
            self.sensor_readings.pop(addr, None)
        self.log(f"{username} left.")
        self.broadcast("server_event", message=f"{username} left.", exclude=addr)

    def record_sensor(self, addr, username, packet):
        try:
            temperature = float(packet.get("temperature", 0))
            humidity = float(packet.get("humidity", 0))
            distance = float(packet.get("distance", 0))
        except (TypeError, ValueError) as exc:
            self.log(f"Bad sensor packet from {username}: {exc}")
            return

        reading = {
            "username": username,
            "temperature": temperature,
            "humidity": humidity,
            "distance": distance,
            "updated": time.time(),
        }
        with self.lock:
            self.sensor_readings[addr] = reading

    def start_file_transfer(self, addr, username, packet):
        transfer_id = packet.get("transfer_id")
        filename = os.path.basename(packet.get("filename") or "received_file")
        try:
            total_chunks = int(packet.get("total_chunks", 0))
            file_size = int(packet.get("size", 0))
        except (TypeError, ValueError) as exc:
            self.log(f"Bad file_start packet from {username}: {exc}")
            return

        if not transfer_id:
            self.log(f"File transfer from {username} did not include an id.")
            return

        with self.lock:
            self.transfers[transfer_id] = {
                "addr": addr,
                "username": username,
                "filename": filename,
                "size": file_size,
                "total_chunks": total_chunks,
                "chunks": {},
                "started": time.time(),
            }

        self.log(f"{username} started sending {filename} ({file_size} bytes, {total_chunks} chunks).")
        self.send_to(addr, "file_status", message=f"Server started receiving {filename}.")

    def receive_file_chunk(self, addr, username, packet):
        transfer_id = packet.get("transfer_id")
        try:
            index = int(packet.get("index"))
            chunk = decode_bytes(packet.get("data", ""))
        except (TypeError, ValueError, binascii.Error) as exc:
            self.log(f"Bad file chunk from {username}: {exc}")
            return

        with self.lock:
            transfer = self.transfers.get(transfer_id)
            if not transfer:
                self.log(f"Chunk {index} from {username} arrived without a file_start packet.")
                return
            if transfer["addr"] != addr:
                self.log(f"Ignored chunk {index} for {transfer['filename']} from an unexpected address.")
                return
            transfer["chunks"][index] = chunk
            received = len(transfer["chunks"])
            total = transfer["total_chunks"]

        if total and received in {1, total}:
            self.log(f"{username} file chunks for {transfer['filename']}: {received}/{total}.")

    def finish_file_transfer(self, addr, username, packet):
        transfer_id = packet.get("transfer_id")
        with self.lock:
            transfer = self.transfers.pop(transfer_id, None)

        if not transfer:
            self.log(f"{username} ended an unknown file transfer.")
            return

        total = transfer["total_chunks"]
        chunks = transfer["chunks"]
        missing = [index for index in range(total) if index not in chunks]
        filename = transfer["filename"]

        if missing:
            self.log(f"Incomplete file from {username}: {filename}. Missing {len(missing)} UDP packet(s).")
            self.send_to(
                addr,
                "file_status",
                message=f"{filename} incomplete: missing {len(missing)} UDP packet(s).",
            )
            return

        self.received_dir.mkdir(exist_ok=True)
        safe_user = self.safe_name(username)
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        target = self.received_dir / f"{timestamp}_{safe_user}_{filename}"
        try:
            with target.open("wb") as file:
                for index in range(total):
                    file.write(chunks[index])
        except OSError as exc:
            self.log(f"Could not save {filename}: {exc}")
            self.send_to(addr, "file_status", message=f"Could not save {filename}: {exc}")
            return

        self.saved_files += 1
        self.log(f"Saved file from {username}: {target}")
        self.send_to(addr, "file_status", message=f"Saved {filename} on the server.")
        self.ui_queue.put(("stats",))

    def broadcast(self, packet_type, exclude=None, **payload):
        with self.lock:
            addrs = list(self.clients.keys())
        for addr in addrs:
            if exclude and addr == exclude:
                continue
            self.send_to(addr, packet_type, **payload)

    def send_to(self, addr, packet_type, **payload):
        if not self.running or not self.sock:
            return
        try:
            self.sock.sendto(make_packet(packet_type, **payload), addr)
        except OSError as exc:
            self.log(f"Could not send {packet_type} to {self.addr_label(addr)}: {exc}")

    def log(self, message):
        timestamp = time.strftime("%H:%M:%S")
        self.ui_queue.put(("log", f"{timestamp}  {message}"))

    def drain_ui_queue(self):
        should_redraw = False
        while True:
            try:
                event = self.ui_queue.get_nowait()
            except queue.Empty:
                break

            event_type = event[0]
            if event_type == "log":
                self.append_log(event[1])
            elif event_type == "stats":
                self.update_stats()
            elif event_type == "redraw":
                should_redraw = True

        if should_redraw:
            self.redraw_clients()
            self.redraw_sensors()
            self.update_stats()

        self.root.after(100, self.drain_ui_queue)

    def append_log(self, message):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", message + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def redraw_clients(self):
        with self.lock:
            clients = list(self.clients.items())

        self.clients_list.delete(0, "end")
        for addr, client in clients:
            label = f"{client['username']}  {self.addr_label(addr)}  seen {self.clock(client['last_seen'])}"
            self.clients_list.insert("end", label)

    def redraw_sensors(self):
        with self.lock:
            readings = list(self.sensor_readings.items())

        for item in self.sensor_table.get_children():
            self.sensor_table.delete(item)

        for addr, reading in readings:
            self.sensor_table.insert(
                "",
                "end",
                values=(
                    f"{reading['username']} ({self.addr_label(addr)})",
                    f"{reading['temperature']:.2f}",
                    f"{reading['humidity']:.2f}",
                    f"{reading['distance']:.2f}",
                    self.clock(reading["updated"]),
                ),
            )

    def update_stats(self):
        with self.lock:
            client_count = len(self.clients)
        self.stats_var.set(
            f"Received: {self.received_packets} | Dropped: {self.dropped_packets} | "
            f"Clients: {client_count} | Files saved: {self.saved_files}"
        )

    @staticmethod
    def addr_label(addr):
        return f"{addr[0]}:{addr[1]}"

    @staticmethod
    def clock(timestamp):
        return time.strftime("%H:%M:%S", time.localtime(timestamp))

    @staticmethod
    def safe_name(value):
        return "".join(char if char.isalnum() or char in "._-" else "_" for char in value)


if __name__ == "__main__":
    UDPServerApp().run()
