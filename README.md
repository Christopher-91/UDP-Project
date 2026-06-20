# UDP Project

This project now demonstrates several UDP concepts in one Tkinter app:

- Multiple clients connected to one UDP server
- GUI dashboards for the server and client
- UDP file transfer using packet chunks
- Packet loss simulation on both client and server
- Real-time sensor data streaming for robotics-style telemetry

## Run

Start the server first:

```bash
python3 Server.py
```

Then start one or more clients in separate terminals:

```bash
python3 Client.py
```

The server binds to `0.0.0.0:9999` by default. Clients connect to `localhost:9999` by default.

## Try the Features

1. Open multiple `Client.py` windows and click **Connect** in each one.
2. Send chat messages between clients.
3. Use **Choose and Send File** to send an image or other file to the server.
4. Move the packet loss slider on the client or server, then send messages/files again.
5. Click **Start Sensor** on a client to stream simulated temperature, humidity, and distance readings to the server.

Received files are saved in:

```text
received_files/
```

UDP does not guarantee delivery, ordering, or reliability. If packet loss is enabled, file transfers may show missing chunks and sensor/chat packets may disappear.
