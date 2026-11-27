"""Build the bundled loops from a goosnav-3D-assets checkout.

Requires Python Playwright, Chromium, Pillow, numpy, ffmpeg, and a three.js
package directory. These are build-time tools only.
"""

import argparse
import base64
import functools
import http.server
import json
import shutil
import subprocess
import tempfile
import threading
from fractions import Fraction
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

DEST = Path(__file__).resolve().parents[1] / "app/library/products"
CLIPS = {"book-two": "book2-item", "booster-pack": "goosklerf-pack-item"}
PRINT = {
    "book-two-alternate": "book2_goosnav_dilemma_altcover",
    "goosklerf-rulebook": "goosklerf_rulebook_2e",
    "zine-09": "goosnav_zine_09",
    "zine-10": "goosnav_zine_10",
    "card-worm-sweater": "goosklerf_wormsweater",
    "card-mobile-burger": "goosklerf_mobile_burger",
    "card-auto-doomscroller": "goosklerf_auto_doomscroller",
}
STAGE = """<!doctype html><script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script>
<script type="module">
import * as T from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
const renderer = new T.WebGLRenderer({antialias:true, alpha:true, preserveDrawingBuffer:true});
renderer.setSize(896,896); renderer.setClearColor(0xffffff,0);
const card=document.createElement('canvas');
card.width=card.height=896;
const ink=card.getContext('2d');

const scene = new T.Scene(), camera = new T.OrthographicCamera(-1,1,1,-1,0.01,200);
camera.position.z=10;
renderer.toneMapping=T.NeutralToneMapping;
const pmrem = new T.PMREMGenerator(renderer);
scene.environment=pmrem.fromScene(new RoomEnvironment(),0.04).texture;
scene.environmentIntensity=0.75;
const light=new T.DirectionalLight(0xffffff,1.25); light.position.set(-3,5,6); scene.add(light);
scene.add(new T.HemisphereLight(0xfff9f0,0xe2e8f1,0.52));
const rig=new T.Group();scene.add(rig);
window.setup=async (printed)=>{
 const gltf=await new GLTFLoader().loadAsync('/model.glb');
 const oriented=new T.Group(); oriented.add(gltf.scene);
 if(printed) gltf.scene.rotation.x=Math.PI/2;
 const bounds=new T.Box3().setFromObject(oriented,true), center=bounds.getCenter(new T.Vector3());
 oriented.position.copy(center).multiplyScalar(-1);
 rig.add(oriented);
 const mixer=new T.AnimationMixer(gltf.scene);
 if(gltf.animations.length) mixer.clipAction(gltf.animations[0]).play();
 function pose(i){
   const u=2*Math.PI*i/96;
   rig.rotation.set(printed?0.10:-0.15, printed?0.19+0.48*Math.sin(u):0.40+u,printed?0.035*Math.cos(u):0,'YXZ');
   mixer.setTime(i/24);rig.updateMatrixWorld(true);
 }
 // One envelope for the entire take prevents cropping and camera pumping.
 const envelope=new T.Box3();
 for(let i=0;i<96;i+=2){pose(i);envelope.union(new T.Box3().setFromObject(rig,true));}
 const size=envelope.getSize(new T.Vector3()), focus=envelope.getCenter(new T.Vector3());
 const span=Math.max(size.x,size.y)*1.12;
 camera.left=camera.bottom=-span/2; camera.right=camera.top=span/2;
 camera.position.set(focus.x,focus.y,focus.z+Math.max(2,size.z*2));camera.updateProjectionMatrix();
 window.frame=(i)=>{pose(i);rig.position.y=span*0.014*Math.sin(i/96*Math.PI*2);renderer.render(scene,camera);
 ink.fillStyle='white'; ink.fillRect(0,0,896,896);
 ink.save(); ink.shadowColor='rgba(33,40,48,0.24)'; ink.shadowBlur=10;
 ink.shadowOffsetX=4; ink.shadowOffsetY=8; ink.drawImage(renderer.domElement,0,0); ink.restore();
 return card.toDataURL('image/png').split(',')[1];};
};
</script>"""


def original_clip(src, out):
    # Measure the union over every frame, including the soft floating shadow.
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-vf",
            "scale=216:270",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 270, 216, 3)
    y, x = np.where((frames.min(axis=(0, 3)) < 232))
    side = min(1080, int(np.ceil(max(np.ptp(x), np.ptp(y)) * 5 * 1.10 / 2)) * 2)
    cx, cy = int((x.min() + x.max() + 1) * 2.5), int((y.min() + y.max() + 1) * 2.5)
    left, top = min(max(0, cx - side // 2), 1080 - side), min(max(0, cy - side // 2), 1350 - side)
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(src),
            "-vf",
            f"crop={side}:{side}:{left}:{top},scale=896:896:flags=lanczos",
            "-an",
            "-c:v",
            "libx264",
            "-crf",
            "17",
            "-pix_fmt",
            "yuv420p",
            str(out),
        ],
        check=True,
    )


def build_catalog():
    """Store first-frame posters and metadata so opening the picker needs no decoder."""
    metadata = {}
    for path in sorted(DEST.glob("*.mp4")):
        output = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,duration,r_frame_rate",
                "-of",
                "json",
                str(path),
            ]
        )
        stream = json.loads(output)["streams"][0]
        metadata[path.stem] = {
            "kind": "video",
            "width": stream["width"],
            "height": stream["height"],
            "duration": float(stream["duration"]),
            "fps": float(Fraction(stream["r_frame_rate"])),
            "has_audio": False,
        }
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-vf",
                "scale=240:240",
                "-q:v",
                "3",
                str(path.with_suffix(".jpg")),
            ],
            check=True,
        )
    (DEST.parent / "products.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("three", type=Path)
    parser.add_argument("--only", nargs="+")
    parser.add_argument("--chromium", help="Path to an installed Chromium executable")
    args = parser.parse_args()
    models = {k: args.library / "props/hq" / (v + ".glb") for k, v in PRINT.items()}
    models.update({p.stem: p for p in sorted((args.library / "exports/odd-products").glob("*.glb"))})
    DEST.mkdir(parents=True, exist_ok=True)
    for key, stem in CLIPS.items():
        if not args.only or key in args.only:
            original_clip(args.library / "videos/end-cards" / (stem + ".mp4"), DEST / (key + ".mp4"))
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = Path(tmp)
        (root / "three").symlink_to(args.three.resolve())
        (root / "index.html").write_text(STAGE)

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=tmp))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=args.chromium, args=["--enable-unsafe-swiftshader"])
        for key, model in models.items():
            if args.only and key not in args.only:
                continue
            print(key, flush=True)
            shutil.copyfile(model, root / "model.glb")
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.wait_for_function("typeof window.setup === 'function'")
            page.evaluate("printed => setup(printed)", key in PRINT)
            with subprocess.Popen(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-y",
                    "-f",
                    "image2pipe",
                    "-framerate",
                    "24",
                    "-i",
                    "-",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-crf",
                    "17",
                    "-pix_fmt",
                    "yuv420p",
                    str(root / "loop.mp4"),
                ],
                stdin=subprocess.PIPE,
            ) as proc:
                for i in range(96):
                    proc.stdin.write(base64.b64decode(page.evaluate("i => frame(i)", i)))
                proc.stdin.close()
                if proc.wait():
                    raise RuntimeError(f"Encoding failed for {key}")
            shutil.copyfile(root / "loop.mp4", DEST / (key + ".part"))
            (DEST / (key + ".part")).replace(DEST / (key + ".mp4"))
            page.close()
        browser.close()
        server.shutdown()
    build_catalog()


if __name__ == "__main__":
    main()
