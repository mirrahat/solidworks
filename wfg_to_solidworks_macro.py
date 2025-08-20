#!/usr/bin/env python3
# Image or text -> JSON spec + SolidWorks macro (LLM only, no Tesseract)
# Usage examples:
#   python wfg_to_solidworks_macro.py --input ".\input\panel.png" --outdir ".\out" --model gpt-5
#   python wfg_to_solidworks_macro.py --input ".\input\note.txt"  --outdir ".\out" --model gpt-5
# .env (same folder as this file): OPENAI_API_KEY=sk-...

import argparse, base64, json, mimetypes, os, re
from pathlib import Path

# Load .env beside this script (so cwd doesn't matter)
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).with_name(".env"), override=True)
except Exception:
    pass

from openai import OpenAI

SYSTEM_PROMPT = """
You are a CAD macro planner. From the provided drawing content, extract dimensions and notes and return ONE JSON object with keys:
- "spec": part spec (units mm) with:
  {
    "part_type": "plate_with_holes" | "flange",
    "units": "mm",
    "params": {
      "width": number,
      "height": number,
      "thickness": number,
      "edge_fillet": number,
      "hole": {
        "diameter": number,
        "pattern": "grid",
        "nx": integer, "ny": integer,
        "pitch_x": number, "pitch_y": number,
        "offset_x": number, "offset_y": number
      }
      // flange fields if used:
      // "outer_diameter", "bore_diameter", "bolt_circle_diameter",
      // "bolt_count", "bolt_diameter"
    }
  }
- "macro_vbs": a SolidWorks VBS macro string that builds the part using those parameters

Rules:
- Assume millimeters. If something is missing, infer sensible defaults and add an 'Assumptions' comment block at the top of the macro.
- Create a new metric part, sketch on Front plane, extrude base, then add hole or cut features.
- Use API calls only and finish with a simple MsgBox.
- Return ONLY valid JSON. No extra commentary.
""".strip()

VBS_HINT = """
' Macro hints:
' Set swApp = CreateObject("SldWorks.Application")
' swApp.Visible = True
' New metric part: swApp.GetUserPreferenceStringValue(1)
' SelectByID2("Front Plane","PLANE",...), SketchManager.CreateCenterRectangle, FeatureExtrusion2
' For holes: sketch circles then FeatureCut4 (through all)
""".strip()

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}

def encode_image_as_data_url(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    if not mime:
        mime = "image/png"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"

def extract_json_text(s: str) -> str:
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, flags=re.S)
    if m:
        return m.group(1)
    start = s.find("{"); end = s.rfind("}")
    if start != -1 and end != -1 and end > start:
        return s[start:end+1]
    return s

def safe_json_loads(s: str) -> dict:
    s = extract_json_text(s)
    try:
        return json.loads(s)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Model did not return valid JSON. {e}\nRaw:\n{s}")

def call_llm_with_image(client: OpenAI, model: str, img_data_url: str) -> dict:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": [
            {"type": "text", "text": "Analyze this drawing image and return JSON with 'spec' and 'macro_vbs'.\n" + VBS_HINT},
            {"type": "image_url", "image_url": {"url": img_data_url}}
        ]}
    ]
    resp = client.chat.completions.create(model=model, messages=messages)
    data = safe_json_loads(resp.choices[0].message.content.strip())
    if "spec" not in data or "macro_vbs" not in data:
        raise RuntimeError("Missing 'spec' or 'macro_vbs' in model output.")
    return data

def call_llm_with_text(client: OpenAI, model: str, text: str) -> dict:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Drawing text:\n\n{text}\n\nReturn JSON with 'spec' and 'macro_vbs'.\n{VBS_HINT}"}
    ]
    resp = client.chat.completions.create(model=model, temperature=0, messages=messages)
    data = safe_json_loads(resp.choices[0].message.content.strip())
    if "spec" not in data or "macro_vbs" not in data:
        raise RuntimeError("Missing 'spec' or 'macro_vbs' in model output.")
    return data

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="Path to image (.png/.jpg/...) or text (.wfg/.txt)")
    ap.add_argument("--outdir", default="out", help="Output folder")
    ap.add_argument("--model", default="gpt-5", help="Model name. Use gpt-5 or gpt-4o")
    ap.add_argument("--api_key", default=None, help="Override OPENAI_API_KEY from .env")
    args = ap.parse_args()

    # --- robust input resolution (works from Demo or Demo\input) ---
    script_dir = Path(__file__).parent.resolve()
    cwd = Path.cwd().resolve()
    raw = Path(args.input)

    candidates = []
    if raw.is_absolute():
        candidates.append(raw)
    else:
        candidates += [
            cwd / raw,                          # current working dir
            script_dir / raw,                   # next to script
            script_dir / "input" / raw.name,    # ./input/<name> next to script
            cwd / "input" / raw.name,           # ./input/<name> from cwd
        ]

    in_path = next((p for p in candidates if p.exists()), None)
    if in_path is None:
        tried = "\n - ".join(str(p) for p in candidates)
        raise FileNotFoundError(f"Input not found. Tried:\n - {tried}")

    api_key = args.api_key or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not found. Put it in .env or pass --api_key")

    client = OpenAI(api_key=api_key)

    if in_path.suffix.lower() in IMAGE_EXTS:
        img_url = encode_image_as_data_url(in_path)
        data = call_llm_with_image(client, args.model, img_url)
    else:
        text = in_path.read_text(encoding="utf-8", errors="ignore")
        if not text.strip():
            raise RuntimeError("Input text is empty.")
        data = call_llm_with_text(client, args.model, text)

    data.setdefault("spec", {}).setdefault("units", "mm")

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "part_spec.json").write_text(json.dumps(data["spec"], indent=2), encoding="utf-8")
    (outdir / "generate_part.vbs").write_text(data["macro_vbs"], encoding="utf-8")

    print(f"Resolved input: {in_path}")
    print(f"Wrote {outdir / 'part_spec.json'}")
    print(f"Wrote {outdir / 'generate_part.vbs'}")
    print("Done.")

if __name__ == "__main__":
    main()
