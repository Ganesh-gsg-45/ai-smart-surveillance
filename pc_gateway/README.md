# Local PC Surveillance Gateway (`pc_gateway`)

Runs on the PC connected to the same Wi-Fi network as the ESP32-CAM. Reads the local MJPEG stream, runs AI object detection locally, and uploads selected JPEG frames + detection metadata over authenticated HTTPS to the Render cloud backend (no Cloudflare Tunnel required).

## Windows Installation

```powershell
cd pc_gateway
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Pairing & Configuration

1. Open **System Settings** (`/settings`) on your Render dashboard (`https://ai-smart-surveillance.onrender.com/settings`).
2. Under **Remote PC Gateway Pairing**, enter a gateway name and click **Generate Pairing Token**.
3. Copy `gateway_config.example.json` to `gateway_config.json`:
   ```powershell
   copy gateway_config.example.json gateway_config.json
   ```
4. Set `camera_ip` (or `stream_url` for your ESP32-CAM) and `gateway_token` in `gateway_config.json` (or via environment variables `CAMERA_IP`, `STREAM_URL`, `GATEWAY_TOKEN`).
   - For lightweight OpenCV motion detection: `"model_type": "opencv_mog2"`.
   - For a local YOLO model (`.pt` file already downloaded): `"model_type": "yolo"`, `"model_path": "yolov8n.pt"` (requires `pip install ultralytics`).
   - If no model is configured: `"model_type": "none"` (reports `AI Detection Not Configured`).

## Start Gateway

```powershell
python main.py
```

Press `Ctrl+C` to stop cleanly.
