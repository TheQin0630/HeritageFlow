"""Decode every frame of a narrated film or Wan job. Keep visual judgments separate."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from src.engine.av_composer import _find_ffmpeg


def check(folder: Path):
    from PIL import Image, ImageChops, ImageStat

    film = folder / "film_plan.json"
    if film.exists():
        plan = json.loads(film.read_text())
        video = folder / "film.mp4"
        expected = sum(s["frames"] for s in plan["shots"])
        fps = plan["fps"]
    else:
        video = folder / "output.mp4"
        expected = json.loads((folder / "job.json").read_text())["frames"]
        fps = json.loads((folder / "result.json").read_text())["fps"]
    ff = _find_ffmpeg()
    if not ff:
        raise RuntimeError("FFmpeg unavailable")
    cmd = [
        ff,
        "-hide_banner",
        "-xerror",
        "-i",
        str(video),
        "-map",
        "0:v:0",
        "-vf",
        "scale=320:180,format=gray",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "-",
    ]
    log = folder / "decode.log"
    previous = None
    frames = []
    with (
        log.open("wb") as err,
        subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err) as proc,
    ):
        while data := proc.stdout.read(320 * 180):
            image = Image.frombytes("L", (320, 180), data)
            change = (
                ImageStat.Stat(ImageChops.difference(image, previous)).mean[0]
                if previous
                else None
            )
            frames.append(
                {
                    "index": len(frames),
                    "sec": len(frames) / fps,
                    "peak": image.getextrema()[1],
                    "change": change,
                }
            )
            previous = image
    if proc.returncode or len(frames) != expected:
        raise ValueError(f"Decode failed or wrong length {len(frames)} / {expected}")
    if film.exists():
        with (folder / "audio.log").open("wb") as audio:
            subprocess.run(
                [
                    ff,
                    "-hide_banner",
                    "-xerror",
                    "-i",
                    str(video),
                    "-map",
                    "0:a:0",
                    "-af",
                    "volumedetect",
                    "-f",
                    "null",
                    "-",
                ],
                stderr=audio,
                check=True,
            )
    report = {
        "count": len(frames),
        "black": [f["index"] for f in frames if f["peak"] < 10],
        "duplicate": [f["index"] for f in frames if f["change"] == 0],
        "cuts": sorted(frames[1:], key=lambda f: f["change"], reverse=True)[:4],
    }
    print(report)
    (folder / "frames.json").write_text(
        json.dumps({"summary": report, "frames": frames}, indent=2)
    )
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    check(cli.parse_args().folder)


def film_report(folder, plan, audit):
    """Write the reproducibility note next to every narrated film."""
    rows = []
    for i, shot in enumerate(plan["shots"], 1):
        region_tag = shot.get("region_id") or shot.get("role") or "-"
        rows.append(
            f"|{i}|{region_tag}|{shot['line']}|{shot['start']} → {shot['end']}|"
            f"{shot['frame_start']}–{shot['frame_start'] + shot['frames'] - 1}|"
            f"{shot['voice_start']}|{shot['encode_seconds']}|"
        )
    source_url = plan.get("source", {}).get("detail_page_url")
    source_label = (
        f"[馆方实拍图]({source_url})" if source_url else f"`{plan['source']['rel_path']}`"
    )
    planner_note = (
        f"规划方式：{plan.get('planner_provider') or plan.get('planner_used') or 'preset_ewer'}"
        + (f"（模型：{plan['planner_model']}）" if plan.get("planner_model") else "")
        + (f"；用户需求：{plan['query']}" if plan.get("query") else "")
    )
    bgm_license = plan.get("bgm", {}).get("license", "CC")
    engine = plan.get("video_engine") or plan.get("visual_mode", "photo")
    method = {
        "photo": "CPU 参数化运镜",
        "model": "导入模型片段",
        "hybrid": "导入片段与真品图混合",
        "wan": "Wan2.2 TI2V-5B，24 fps，13 潜帧，UniPC，逐镜独立参考",
        "causvid": "CausVid 1.3B，16 fps，81 帧，蒸馏配置，逐镜重新锚定，无负向提示词",
    }.get(engine, engine)
    inputs = json.dumps(plan.get("generation") or [s.get("visual_source") for s in plan["shots"]],
                        ensure_ascii=False, indent=2)
    note = f"""# {plan["title"]} · 有声短片

## 共享条件
1920×1080，{plan["fps"]} fps，{audit["count"]} 帧，{plan["duration"]:.3f} 秒。{method}，H.264 + AAC。

## 组别与方法
单组 {method}，验证细节可读性、视觉区域绑定与配音时间轴。{planner_note}。主真品图来源 {source_label}，仓库路径为 `{plan["source"]["rel_path"]}`。仅供学术研究。模型镜头按旁白时间轴重采样。

## 逐镜输入
坐标为对应源图画布（主画布宽 {plan["canvas_width"]}）下的中心 x、中心 y、取景宽度。帧号从 0 开始，编码耗时仅计逐镜写入。

|镜头|视觉区域/角色|旁白原文|取景参数|帧号|人声起点（秒）|编码（秒）|
|---|---|---|---|---|---|---|
{chr(10).join(rows)}

~~~~json
{inputs}
~~~~

旁白使用 {plan["voice"]}。配乐为 [{plan["bgm"]["title"]}]({plan["bgm"]["source_url"]})，{plan["bgm"]["author"]}，{bgm_license}，从第 {plan["music_offset"]} 秒截取，调整响度、淡入淡出和人声侧链压缩。现代演奏仅用于配乐。

## 输出核验
[成片](film.mp4) · [逐秒抽帧](film_sheet.jpg) · [分镜及音轨](film_plan.json) · [全部帧统计](frames.json) · [解码日志](decode.log) · [音量](audio.log)

逐帧缩小到 320×180 灰度后检查。黑帧索引 {audit["black"]}，相邻完全重复帧索引 {audit["duplicate"]}。此检查只反映技术完整性。纹饰保真与讲画对应仍需目视核验。
"""
    (folder / "README.md").write_text(note, encoding="utf-8")
