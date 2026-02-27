from __future__ import annotations
"""vision_tool.py – detekcja oparta na markerach ArUco (DICT_ARUCO_ORIGINAL).

Markery na robocie:
    ID=0  S1-base      - baza, nieruchoma (punkt odniesienia)
    ID=1  S2-shoulder  - os serwa S2
    ID=2  S3-elbow     - os serwa S3
    ID=3  gripper      - koncowka szczypiec
    ID=4  pen-target   - cel chwytu

Klucze get_state() [backward-compat z track_pen]:
    detected        – True jesli ID=4 widoczny
    x, y            – centrum ID=4 [px]
    confidence      – 1.0 / 0.0
    gripper_tip     – {"detected","x","y"} z ID=3
    red_blobs       – [{"x","y"}] z ID=0,1,2
    markers         – {id: {"x","y","angle_deg"}}
    frame_width, frame_height, age_s
"""
import threading, time, math, http.server, socketserver
import cv2
import numpy as np
from config import CAMERA_INDEX, MJPEG_PORT

ARUCO_DICT_ID = cv2.aruco.DICT_ARUCO_ORIGINAL
MARKER_MM     = 30.0

MARKER_ROLE = {0:"S1-base", 1:"S2-shoulder", 2:"S3-elbow", 3:"gripper", 4:"pen-target"}
_JOINT_IDS  = {0, 1, 2}
_GRIPPER_ID = 3
_PEN_ID     = 4
_DIST_COEFFS = np.zeros((4,1))


def _build_detector():
    d = cv2.aruco.getPredefinedDictionary(ARUCO_DICT_ID)
    return cv2.aruco.ArucoDetector(d, cv2.aruco.DetectorParameters())

_DETECTOR = _build_detector()


def _cam_matrix(w:int, h:int) -> np.ndarray:
    fx = 800.0
    return np.array([[fx,0,w/2],[0,fx,h/2],[0,0,1]], dtype=np.float64)


def _marker_obj_pts() -> np.ndarray:
    s = MARKER_MM/2.0
    return np.array([[-s,s,0],[s,s,0],[s,-s,0],[-s,-s,0]], dtype=np.float32)


# ── ArUco detekcja ─────────────────────────────────────────────────────────────

def _detect_aruco_all(frame: np.ndarray) -> dict:
    """Zwraca {id: {x,y,angle_deg,pixel_size,tvec,corners}}."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    corners_list, ids, _ = _DETECTOR.detectMarkers(gray)
    result = {}
    if ids is None:
        return result
    h, w = frame.shape[:2]
    cam = _cam_matrix(w, h)
    for corners, mid in zip(corners_list, ids.flatten()):
        c  = corners.reshape((4,2))
        cx = float(c[:,0].mean()); cy = float(c[:,1].mean())
        tl, tr, br, bl = c[0], c[1], c[2], c[3]
        angle = math.degrees(math.atan2(float(tr[1]-tl[1]), float(tr[0]-tl[0])))
        # Pixel size = average of top-edge width and left-edge height
        px_w = float(np.linalg.norm(tr - tl))
        px_h = float(np.linalg.norm(bl - tl))
        pixel_size = round((px_w + px_h) / 2.0, 1)
        # 3D position in camera frame (mm) via solvePnP – used for lateral S1 correction
        tvec: list | None = None
        try:
            ok, _, tv = cv2.solvePnP(
                _marker_obj_pts(), corners.reshape((1, 4, 2)).astype(np.float32),
                cam, _DIST_COEFFS, flags=cv2.SOLVEPNP_IPPE_SQUARE)
            if ok:
                tvec = [round(float(tv[0, 0]), 1),
                        round(float(tv[1, 0]), 1),
                        round(float(tv[2, 0]), 1)]  # [X_lateral, Y_vert, Z_depth] mm
        except Exception:
            pass
        result[int(mid)] = {
            "x": int(cx), "y": int(cy), "angle_deg": round(angle, 2),
            "pixel_size": pixel_size, "tvec": tvec, "corners": c,
        }
    return result


def _markers_to_state(markers:dict, fw:int, fh:int) -> dict:
    pen  = markers.get(_PEN_ID)
    grip = markers.get(_GRIPPER_ID)
    red_blobs = [{"x":markers[i]["x"],"y":markers[i]["y"]}
                 for i in sorted(_JOINT_IDS) if i in markers]
    return {
        "detected":   pen is not None,
        "x":          pen["x"] if pen else None,
        "y":          pen["y"] if pen else None,
        "confidence": 1.0      if pen else 0.0,
        "label":      "pen"    if pen else None,
        "width": None, "height": None,
        "gripper_tip": {"detected":True,"x":grip["x"],"y":grip["y"]} if grip
                  else {"detected":False},
        "red_blobs":  red_blobs,
        "markers":    {k: {kk: vv for kk, vv in v.items() if kk != "corners"}
                       for k, v in markers.items()},
        "frame_width": fw, "frame_height": fh,
    }


# ── Rysowanie overlay ──────────────────────────────────────────────────────────

def _draw_aruco_frame(frame:np.ndarray, state:dict, markers:dict) -> np.ndarray:
    out = frame.copy()
    h, w = out.shape[:2]
    cam  = _cam_matrix(w,h)

    for mid, mdata in markers.items():
        cx, cy = int(mdata["x"]), int(mdata["y"])
        role   = MARKER_ROLE.get(mid, f"ID={mid}")
        col    = (0,80,255) if mid==_PEN_ID else (0,200,0) if mid==_GRIPPER_ID else (180,100,0)
        pts    = mdata["corners"].reshape((-1,1,2)).astype(np.int32)
        cv2.polylines(out,[pts],True,col,2)
        cv2.circle(out,(cx,cy),5,col,-1)
        cv2.putText(out,f"#{mid} {role}",(cx+8,cy-6),cv2.FONT_HERSHEY_SIMPLEX,0.50,col,2)
        cv2.putText(out,f"x={cx}",       (cx+8,cy+12),cv2.FONT_HERSHEY_SIMPLEX,0.42,col,1)
        try:
            c4 = mdata["corners"].reshape((1,4,2)).astype(np.float32)
            ok,rvec,tvec = cv2.solvePnP(_marker_obj_pts(),c4,cam,_DIST_COEFFS,
                                         flags=cv2.SOLVEPNP_IPPE_SQUARE)
            if ok:
                cv2.drawFrameAxes(out,cam,_DIST_COEFFS,rvec,tvec,MARKER_MM*0.5)
                dist_cm = float(np.linalg.norm(tvec))/10.0
                cv2.putText(out,f"{dist_cm:.1f}cm",(cx+8,cy+26),
                            cv2.FONT_HERSHEY_SIMPLEX,0.42,(0,200,255),1)
        except Exception:
            pass

    grip = state.get("gripper_tip",{})
    if state.get("detected") and grip.get("detected"):
        gx,gy = grip["x"],grip["y"]
        px,py = state["x"],state["y"]
        cv2.arrowedLine(out,(gx,gy),(px,py),(255,200,0),2,tipLength=0.15)
        cv2.putText(out,f"dx={px-gx:+d}px",(gx,gy-14),cv2.FONT_HERSHEY_SIMPLEX,0.55,(255,200,0),2)

    pen_s = f"pen x={state['x']}" if state.get("detected") else "pen: NOT DETECTED"
    cv2.rectangle(out,(0,h-22),(w,h),(30,30,30),-1)
    cv2.putText(out,f"markers={len(markers)}  {pen_s}  w={w}",(6,h-6),
                cv2.FONT_HERSHEY_SIMPLEX,0.42,(255,255,255),1)
    return out


def draw_overlay(frame, pen_result, red_result=None, green_result=None):
    """Backward-compat wrapper."""
    return _draw_aruco_frame(frame, pen_result, {})


# ── PenTracker ─────────────────────────────────────────────────────────────────

class PenTracker:
    """Watek tla – ciagla analiza klatek ArUco. Interfejs identyczny jak HSV."""
    FRAME_INTERVAL = 0.05

    def __init__(self, camera_index:int=0):
        self._index = camera_index
        self._cap = self._thread = self._mjpeg = None
        self._running = False
        self._lock = threading.Lock()
        self._state: dict = {"detected":False,"frame_width":640,"frame_height":480,
                              "markers":{},"gripper_tip":{"detected":False},"red_blobs":[]}
        self._latest_frame = None

    def start(self, mjpeg=None) -> bool:
        cap = cv2.VideoCapture(self._index)
        if not cap.isOpened(): return False
        for _ in range(6): cap.read()
        self._cap, self._mjpeg, self._running = cap, mjpeg, True
        self._thread = threading.Thread(target=self._loop, daemon=True, name="PenTracker")
        self._thread.start()
        return True

    def stop(self):
        self._running = False
        if self._thread: self._thread.join(timeout=2.0); self._thread = None
        if self._cap: self._cap.release(); self._cap = None

    def get_state(self) -> dict:
        with self._lock: s = dict(self._state)
        if "_ts" in s: s["age_s"] = round(time.monotonic()-s["_ts"],3)
        return s

    def is_running(self) -> bool:
        return self._running and self._thread is not None and self._thread.is_alive()

    def _loop(self):
        while self._running:
            t0 = time.monotonic()
            ret, frame = self._cap.read()
            if not ret or frame is None: time.sleep(0.1); continue
            h, w    = frame.shape[:2]
            markers = _detect_aruco_all(frame)
            state   = _markers_to_state(markers, w, h)
            state["_ts"] = time.monotonic()
            with self._lock:
                self._state = state; self._latest_frame = frame
            if self._mjpeg is not None:
                self._mjpeg.push_aruco(frame, state, markers)
            sl = max(0.0, self.FRAME_INTERVAL-(time.monotonic()-t0))
            if sl > 0: time.sleep(sl)


# ── MJPEGServer ────────────────────────────────────────────────────────────────

class MJPEGServer:
    PORT = 5800

    def __init__(self):
        self._jpeg = b""; self._lock = threading.Lock()
        self._server = self._thread = None

    def push_aruco(self, frame_bgr, state:dict, markers:dict):
        annotated = _draw_aruco_frame(frame_bgr, state, markers)
        ok, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY,75])
        if ok:
            with self._lock: self._jpeg = buf.tobytes()

    def push(self, frame_bgr, pen_result, red_result, green_result):
        """Backward-compat."""
        self.push_aruco(frame_bgr, pen_result, {})

    def _get_jpeg(self):
        with self._lock: return self._jpeg

    def start(self) -> str:
        outer = self
        class _Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self,*a): pass
            def do_GET(self):
                if self.path in ("/","/index.html"):
                    body = b"<html><body style='background:#111;margin:0'><img src='/stream' style='max-width:100%'></body></html>"
                    self.send_response(200)
                    self.send_header("Content-Type","text/html")
                    self.send_header("Content-Length",str(len(body)))
                    self.end_headers(); self.wfile.write(body)
                elif self.path=="/stream":
                    self.send_response(200)
                    self.send_header("Content-Type","multipart/x-mixed-replace; boundary=frame")
                    self.end_headers()
                    try:
                        while True:
                            j=outer._get_jpeg()
                            if j:
                                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"+j+b"\r\n")
                                self.wfile.flush()
                            time.sleep(0.05)
                    except (BrokenPipeError,ConnectionResetError): pass
                else: self.send_response(404); self.end_headers()

        class _ReuseServer(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads      = True  # wątki handlerów nie blokują shutdown()

        self._server = _ReuseServer(("",self.PORT),_Handler)
        self._thread = threading.Thread(target=self._server.serve_forever,daemon=True,name="MJPEGServer")
        self._thread.start()
        return f"http://localhost:{self.PORT}/"

    def stop(self):
        if self._server: self._server.shutdown(); self._server = None


# ── Single-shot ────────────────────────────────────────────────────────────────

def detect_pen() -> dict:
    """Pojedyncze ujeciee kamery + ArUco. Legacy/standalone."""
    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        return {"detected":False,"error":"camera not available",
                "markers":{},"gripper_tip":{"detected":False},"red_blobs":[]}
    for _ in range(6): cap.read()
    ret, frame = cap.read(); cap.release()
    if not ret or frame is None:
        return {"detected":False,"error":"capture failed",
                "markers":{},"gripper_tip":{"detected":False},"red_blobs":[]}
    h,w = frame.shape[:2]
    return _markers_to_state(_detect_aruco_all(frame), w, h)


if __name__ == "__main__":
    import json; print(json.dumps(detect_pen(), indent=2))
