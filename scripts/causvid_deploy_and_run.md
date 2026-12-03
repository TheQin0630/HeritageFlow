# CausVid（Wan2.1-T2V-1.3B）远程服务器部署与多镜头推理手册

> 目标机器：`server3090-6`（`lijingqin@3090-6.grifcc.top`，RTX 3090 24GB）
> 上游数据：`/Users/theqin/XDU/毕业设计/HeritageFlow/data/causvid_exports/`（已通过 `plan_generator.py --export-all-causvid` 生成全部 12 件文物的 manifest 与 prompt 文件）

---

## 一、在 Mac 本地同步脚本与多镜头 Prompt 到服务器

```bash
# 1. 创建远程目录
ssh -p 22 lijingqin@3090-6.grifcc.top "mkdir -p ~/projects/artifact_causvid/exports"

# 2. 上传一键安装脚本、自研多镜头路由脚本与 12 件文物 CausVid 导出包
scp -P 22 "/Users/theqin/XDU/毕业设计/HeritageFlow/scripts/setup_causvid_server.sh" \
    "/Users/theqin/XDU/毕业设计/HeritageFlow/scripts/causvid_multishot_router.py" \
    lijingqin@3090-6.grifcc.top:~/projects/artifact_causvid/

scp -P 22 -r "/Users/theqin/XDU/毕业设计/HeritageFlow/data/causvid_exports/"* \
    lijingqin@3090-6.grifcc.top:~/projects/artifact_causvid/exports/
```

---

## 二、登录服务器并一键安装 CausVid 与权重

```bash
ssh -p 22 lijingqin@3090-6.grifcc.top
cd ~/projects/artifact_causvid
chmod +x setup_causvid_server.sh
bash setup_causvid_server.sh
```

> 说明：脚本默认启用 `HF_ENDPOINT=https://hf-mirror.com` 镜像加速下载 `Wan-AI/Wan2.1-T2V-1.3B` 与 `tianweiy/CausVid`。完成后先确认实际权重目录名：
> ```bash
> ls -la ~/projects/CausVid/checkpoints/causvid_1.3b
> ```

---

## 三、选定空闲显卡并运行《鎏金舞马衔杯纹银壶》实测

先看空闲卡（假设 `GPU 5` 空闲，按实际替换）：
```bash
nvidia-smi --query-gpu=index,memory.free,utilization.gpu --format=csv
```

### 3.1 方案 A：分镜逐条 5 秒 3-4 步极速生成（对应 `hard_cut` 硬切验证）
```bash
conda activate causvid
cd ~/projects/CausVid

# 指定权重子目录（根据上一步 ls 结果替换为实际目录，如 checkpoints/causvid_1.3b/autoregressive_checkpoint）
CKPT_DIR="checkpoints/causvid_1.3b/autoregressive_checkpoint"

CUDA_VISIBLE_DEVICES=5 python minimal_inference/autoregressive_inference.py \
    --config_path configs/wan_causal_dmd.yaml \
    --checkpoint_folder "${CKPT_DIR}" \
    --output_folder ~/projects/artifact_causvid/outputs/ewer_shots \
    --prompt_file_path ~/projects/artifact_causvid/exports/tang_gilt_silver_ewer_causvid_prompts.txt
```

### 3.2 方案 B：使用自研多镜头路由器做严格 A/B 对比（Baseline vs Ours）
```bash
# Baseline（不区分 hard_cut，强行单流连续滚动）
CUDA_VISIBLE_DEVICES=5 python ~/projects/artifact_causvid/causvid_multishot_router.py \
    --manifest ~/projects/artifact_causvid/exports/tang_gilt_silver_ewer_causvid_manifest.json \
    --mode baseline_naive \
    --causvid-repo ~/projects/CausVid \
    --checkpoint-folder "${CKPT_DIR}" \
    --output-dir ~/projects/artifact_causvid/outputs

# Ours（按 transition_type 自动切分因果段：Shot 1 独立锚定 -> hard_cut 重置 KV -> Shot 2+3 连续流）
CUDA_VISIBLE_DEVICES=5 python ~/projects/artifact_causvid/causvid_multishot_router.py \
    --manifest ~/projects/artifact_causvid/exports/tang_gilt_silver_ewer_causvid_manifest.json \
    --mode routed_ours \
    --causvid-repo ~/projects/CausVid \
    --checkpoint-folder "${CKPT_DIR}" \
    --output-dir ~/projects/artifact_causvid/outputs
```

---

## 四、拉回 Mac 本地查看对比

```bash
mkdir -p "/Users/theqin/XDU/毕业设计/code_outputs/CausVid_outputs"
scp -P 22 -r lijingqin@3090-6.grifcc.top:~/projects/artifact_causvid/outputs/* \
    "/Users/theqin/XDU/毕业设计/code_outputs/CausVid_outputs/"
```

---

## 五、常见报错速查（仅在发生报错时参考）

1. **`flash_attn` 编译慢或 CUDA 版本不匹配**：确认 `nvcc -V` 版本后安装对应预编译 wheel，或执行 `pip install flash-attn --no-build-isolation`。
2. **`checkpoint_folder` 找不到模型文件**：运行 `find ~/projects/CausVid/checkpoints/causvid_1.3b -maxdepth 3` 找到含 `.pt` / `.safetensors` 的实际目录路径，替换 `CKPT_DIR`。
3. **显存接近 24GB**：确保未同时占用该卡，并在 `configs/wan_causal_dmd.yaml` 中保持默认 `480p`（`832×480`）与 `bf16`。
