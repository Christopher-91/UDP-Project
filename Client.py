import math
import os
import queue
import random
import socket
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

from udp_protocol import FILE_CHUNK_SIZE, encode_bytes, make_packet, new_id, parse_packet


class UDPClientApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("UDP Client - Chat, Files, Sensor")
        self.root.minsize(780, 620)

        self.client_id = new_id()
        self.sock = None
        self.server_addr = None
        self.running = False
        self.sensor_running = False
        self.username = f"client-{self.client_id[:4]}"
        self.sensor_interval = 1.0
        self.drop_rate = 0.0
        self.sent_packets = 0
        self.dropped_packets = 0
        self.received_packets = 0
        self.ui_queue = queue.Queue()

        self.build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(100, self.drain_ui_queue)

    def build_ui(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        main = ttk.Frame(self.root, padding=12)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)

        connection = ttk.LabelFrame(main, text="Connection", padding=10)
        connection.grid(row=0, column=0, sticky="ew")
        for column in range(8):
            connection.columnconfigure(column, weight=1)

        self.host_var = tk.StringVar(value="localhost")
        self.port_var = tk.StringVar(value="9999")
        self.name_var = tk.StringVar(value=self.username)

        ttk.Label(connection, text="Server").grid(row=0, column=0, sticky="w")
        ttk.Entry(connection, textvariable=self.host_var, width=16).grid(row=0, column=1, sticky="ew", padx=(6, 12))
        ttk.Label(connection, text="Port").grid(row=0, column=2, sticky="w")
        ttk.Entry(connection, textvariable=self.port_var, width=8).grid(row=0, column=3, sticky="ew", padx=(6, 12))
        ttk.Label(connection, text="Name").grid(row=0, column=4, sticky="w")
        ttk.Entry(connection, textvariable=self.name_var, width=16).grid(row=0, column=5, sticky="ew", padx=(6, 12))

        self.connect_button = ttk.Button(connection, text="Connect", command=self.connect)
        self.connect_button.grid(row=0, column=6, sticky="ew", padx=(0, 6))
        self.disconnect_button = ttk.Button(connection, text="Disconnect", command=self.disconnect, state="disabled")
        self.disconnect_button.grid(row=0, column=7, sticky="ew")

        loss = ttk.LabelFrame(main, text="UDP Packet Loss Simulation", padding=10)
        loss.grid(row=1, column=0, sticky="ew", pady=(10, 10))
        loss.columnconfigure(1, weight=1)
        self.loss_label_var = tk.StringVar(value="Outgoing drop rate: 0%")
        ttk.Label(loss, textvariable=self.loss_label_var).grid(row=0, column=0, sticky="w", padx=(0, 12))
        self.loss_scale = ttk.Scale(loss, from_=0, to=70, command=self.update_loss_rate)
        self.loss_scale.grid(row=0, column=1, sticky="ew")

        body = ttk.Frame(main)
        body.grid(row=2, column=0, sticky="nsew")
        body.columnconfigure(0, weight=2)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        chat_frame = ttk.LabelFrame(body, text="Chat", padding=10)
        chat_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        chat_frame.columnconfigure(0, weight=1)
        chat_frame.rowconfigure(0, weight=1)

        self.chat_log = scrolledtext.ScrolledText(chat_frame, height=18, state="disabled", wrap="word")
        self.chat_log.grid(row=0, column=0, columnspan=2, sticky="nsew")

        self.message_var = tk.StringVar()
        self.message_entry = ttk.Entry(chat_frame, textvariable=self.message_var)
        self.message_entry.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        self.message_entry.bind("<Return>", lambda _event: self.send_chat())
        ttk.Button(chat_frame, text="Send", command=self.send_chat).grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=(10, 0))

        tools = ttk.Frame(body)
        tools.grid(row=0, column=1, sticky="nsew")
        tools.columnconfigure(0, weight=1)

        file_frame = ttk.LabelFrame(tools, text="File Transfer", padding=10)
        file_frame.grid(row=0, column=0, sticky="ew")
        file_frame.columnconfigure(0, weight=1)
        ttk.Button(file_frame, text="Choose and Send File", command=self.choose_and_send_file).grid(row=0, column=0, sticky="ew")
        self.file_status_var = tk.StringVar(value="No file queued")
        ttk.Label(file_frame, textvariable=self.file_status_var, wraplength=240).grid(row=1, column=0, sticky="ew", pady=(8, 4))
        self.file_progress_var = tk.DoubleVar(value=0)
        ttk.Progressbar(file_frame, variable=self.file_progress_var, maximum=100).grid(row=2, column=0, sticky="ew")

        sensor_frame = ttk.LabelFrame(tools, text="Real-Time Sensor Simulator", padding=10)
        sensor_frame.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        sensor_frame.columnconfigure(1, weight=1)

        self.sensor_button = ttk.Button(sensor_frame, text="Start Sensor", command=self.toggle_sensor)
        self.sensor_button.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(sensor_frame, text="Interval").grid(row=1, column=0, sticky="w", pady=(10, 0))
        self.sensor_interval_var = tk.DoubleVar(value=1.0)
        sensor_interval = ttk.Spinbox(
            sensor_frame,
            textvariable=self.sensor_interval_var,
            from_=0.2,
            to=10,
            increment=0.1,
            width=8,
            command=self.update_sensor_interval,
        )
        sensor_interval.grid(
            row=1, column=1, sticky="ew", pady=(10, 0)
        )
        sensor_interval.bind("<FocusOut>", lambda _event: self.update_sensor_interval())
        sensor_interval.bind("<Return>", lambda _event: self.update_sensor_interval())

        self.temperature_var = tk.StringVar(value="Temperature: -- C")
        self.humidity_var = tk.StringVar(value="Humidity: -- %")
        self.distance_var = tk.StringVar(value="Distance: -- cm")
        ttk.Label(sensor_frame, textvariable=self.temperature_var).grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Label(sensor_frame, textvariable=self.humidity_var).grid(row=3, column=0, columnspan=2, sticky="w")
        ttk.Label(sensor_frame, textvariable=self.distance_var).grid(row=4, column=0, columnspan=2, sticky="w")

        status_frame = ttk.LabelFrame(tools, text="Status", padding=10)
        status_frame.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.status_var = tk.StringVar(value="Disconnected")
        ttk.Label(status_frame, textvariable=self.status_var, wraplength=240).grid(row=0, column=0, sticky="ew")

    def run(self):
        self.root.mainloop()

    def update_loss_rate(self, value):
        self.drop_rate = float(value)
        self.loss_label_var.set(f"Outgoing drop rate: {self.drop_rate:.0f}%")

    def connect(self):
        if self.running:
            return

        try:
            port = int(self.port_var.get())
            self.server_addr = (self.host_var.get().strip() or "localhost", port)
            self.username = self.name_var.get().strip() or self.client_id[:8]
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.bind(("0.0.0.0", 0))
            self.sock.settimeout(0.4)
        except OSError as exc:
            messagebox.showerror("Connection error", str(exc))
            return
        except ValueError:
            messagebox.showerror("Connection error", "Port must be a number.")
            return

        self.running = True
        threading.Thread(target=self.listen_loop, daemon=True).start()
        self.send_packet("register")
        local_host, local_port = self.sock.getsockname()
        self.log(f"Connected to {self.server_addr[0]}:{self.server_addr[1]} from UDP port {local_port}.")
        self.connect_button.configure(state="disabled")
        self.disconnect_button.configure(state="normal")
        self.status_var.set("Connected")

    def disconnect(self):
        if not self.running:
            return

        self.send_packet("exit")
        self.running = False
        self.sensor_running = False
        if self.sock:
            self.sock.close()
            self.sock = None

        self.sensor_button.configure(text="Start Sensor")
        self.connect_button.configure(state="normal")
        self.disconnect_button.configure(state="disabled")
        self.status_var.set("Disconnected")
        self.log("Disconnected.")

    def close(self):
        self.disconnect()
        self.root.destroy()

    def send_packet(self, packet_type, **payload):
        if not self.running or not self.sock or not self.server_addr:
            self.log("Connect to the server before sending data.")
            return False

        packet = make_packet(packet_type, client_id=self.client_id, username=self.username, **payload)

        if random.random() < self.drop_rate / 100:
            self.dropped_packets += 1
            self.log(f"[DROP] Simulated outgoing loss for {packet_type} packet.")
            self.ui_queue.put(("stats",))
            return False

        try:
            self.sock.sendto(packet, self.server_addr)
        except OSError as exc:
            self.log(f"Send failed: {exc}")
            return False

        self.sent_packets += 1
        self.ui_queue.put(("stats",))
        return True

    def listen_loop(self):
        while self.running and self.sock:
            try:
                data, _addr = self.sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break

            self.received_packets += 1
            self.ui_queue.put(("stats",))
            try:
                packet = parse_packet(data)
            except (UnicodeDecodeError, ValueError) as exc:
                self.log(f"Received unreadable packet: {exc}")
                continue
            self.handle_packet(packet)

    def handle_packet(self, packet):
        packet_type = packet.get("type")
        if packet_type == "chat":
            self.log(f"[{packet.get('username', 'unknown')}] {packet.get('message', '')}")
        elif packet_type == "server_event":
            self.log(f"[server] {packet.get('message', '')}")
        elif packet_type == "file_status":
            self.log(f"[file] {packet.get('message', '')}")
        else:
            self.log(f"Received {packet_type or 'unknown'} packet from server.")

    def send_chat(self):
        message = self.message_var.get().strip()
        if not message:
            return
        if self.send_packet("chat", message=message):
            self.message_var.set("")

    def choose_and_send_file(self):
        if not self.running:
            messagebox.showinfo("Connect first", "Connect to the UDP server before sending a file.")
            return

        path = filedialog.askopenfilename()
        if not path:
            return

        threading.Thread(target=self.send_file, args=(path,), daemon=True).start()

    def send_file(self, path):
        try:
            file_size = os.path.getsize(path)
            total_chunks = math.ceil(file_size / FILE_CHUNK_SIZE) if file_size else 0
            filename = os.path.basename(path)
            transfer_id = new_id()

            self.ui_queue.put(("file_progress", 0, f"Sending {filename} ({total_chunks} chunks)..."))
            self.send_packet(
                "file_start",
                transfer_id=transfer_id,
                filename=filename,
                size=file_size,
                total_chunks=total_chunks,
            )

            with open(path, "rb") as file:
                index = 0
                while self.running:
                    chunk = file.read(FILE_CHUNK_SIZE)
                    if not chunk:
                        break
                    self.send_packet(
                        "file_chunk",
                        transfer_id=transfer_id,
                        index=index,
                        data=encode_bytes(chunk),
                    )
                    index += 1
                    percent = (index / total_chunks) * 100 if total_chunks else 100
                    self.ui_queue.put(("file_progress", percent, f"Sending {filename}: {index}/{total_chunks} chunks"))
                    time.sleep(0.006)

            self.send_packet("file_end", transfer_id=transfer_id, filename=filename)
            self.ui_queue.put(("file_progress", 100, f"Finished sending {filename}."))
        except OSError as exc:
            self.log(f"File send failed: {exc}")

    def toggle_sensor(self):
        if not self.running:
            messagebox.showinfo("Connect first", "Connect to the UDP server before starting the sensor.")
            return

        if self.sensor_running:
            self.sensor_running = False
            self.sensor_button.configure(text="Start Sensor")
            self.log("Sensor stream stopped.")
            return

        self.sensor_running = True
        self.sensor_button.configure(text="Stop Sensor")
        threading.Thread(target=self.sensor_loop, daemon=True).start()
        self.log("Sensor stream started.")

    def sensor_loop(self):
        phase = random.random() * math.tau
        while self.running and self.sensor_running:
            now = time.time()
            temperature = 24 + math.sin(now / 8 + phase) * 3 + random.uniform(-0.4, 0.4)
            humidity = 48 + math.sin(now / 11 + phase) * 8 + random.uniform(-1.5, 1.5)
            distance = 90 + math.sin(now / 5 + phase) * 25 + random.uniform(-3, 3)

            reading = {
                "temperature": round(temperature, 2),
                "humidity": round(humidity, 2),
                "distance": round(distance, 2),
            }
            self.send_packet("sensor", **reading)
            self.ui_queue.put(("sensor", reading))

            time.sleep(self.sensor_interval)

    def log(self, message):
        timestamp = time.strftime("%H:%M:%S")
        self.ui_queue.put(("log", f"{timestamp}  {message}"))

    def update_sensor_interval(self):
        try:
            self.sensor_interval = max(0.2, float(self.sensor_interval_var.get()))
        except (TypeError, ValueError, tk.TclError):
            self.sensor_interval = 1.0
            self.sensor_interval_var.set(self.sensor_interval)

    def drain_ui_queue(self):
        while True:
            try:
                event = self.ui_queue.get_nowait()
            except queue.Empty:
                break

            event_type = event[0]
            if event_type == "log":
                self.append_chat(event[1])
            elif event_type == "stats":
                self.update_status()
            elif event_type == "file_progress":
                _event_type, percent, message = event
                self.file_progress_var.set(percent)
                self.file_status_var.set(message)
            elif event_type == "sensor":
                reading = event[1]
                self.temperature_var.set(f"Temperature: {reading['temperature']:.2f} C")
                self.humidity_var.set(f"Humidity: {reading['humidity']:.2f} %")
                self.distance_var.set(f"Distance: {reading['distance']:.2f} cm")

        self.root.after(100, self.drain_ui_queue)

    def append_chat(self, message):
        self.chat_log.configure(state="normal")
        self.chat_log.insert("end", message + "\n")
        self.chat_log.see("end")
        self.chat_log.configure(state="disabled")

    def update_status(self):
        state = "Connected" if self.running else "Disconnected"
        self.status_var.set(
            f"{state} | Sent: {self.sent_packets} | Received: {self.received_packets} | Simulated drops: {self.dropped_packets}"
        )


if __name__ == "__main__":
    UDPClientApp().run()
