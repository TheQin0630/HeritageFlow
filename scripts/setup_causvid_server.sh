#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# CausVid (Wan2.1-T2V-1.3B) One-Shot Setup Script for server3090-6 (24GB RTX 3090)
# Usage on remote server:
#   bash setup_causvid_server.sh
# ==============================================================================

PROJ_ROOT="${HOME}/projects/CausVid"
CONDA_ENV_NAME="causvid"

# Use domestic HuggingFace mirror by default (override via HF_ENDPOINT env if needed)
export HF_ENDPOINT="${HF_ENDPOINT:-https://hf-mirror.com}"
export HF_HUB_ENABLE_HF_TRANSFER=1

echo "[1/5] Checking GPU and disk space..."
nvidia-smi --query-gpu=index,name,memory.total,memory.free --format=csv
df -h "${HOME}"

echo "[2/5] Cloning tianweiy/CausVid into ${PROJ_ROOT}..."
mkdir -p "${HOME}/projects"
if [ ! -d "${PROJ_ROOT}/.git" ]; then
    git clone https://github.com/tianweiy/CausVid.git "${PROJ_ROOT}"
else
    echo "Repository already exists at ${PROJ_ROOT}, skipping clone."
fi
cd "${PROJ_ROOT}"

echo "[3/5] Creating/activating conda environment: ${CONDA_ENV_NAME}..."
source "$(conda info --base)/etc/profile.d/conda.sh"
if ! conda env list | awk '{print $1}' | grep -qx "${CONDA_ENV_NAME}"; then
    conda create -n "${CONDA_ENV_NAME}" python=3.10 -y
fi
conda activate "${CONDA_ENV_NAME}"

echo "[4/5] Installing PyTorch, CausVid dependencies, and huggingface_hub..."
pip install -U pip
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121
pip install -r requirements.txt
pip install -U "huggingface_hub[cli]" hf_transfer
python setup.py develop

echo "[5/5] Downloading Wan2.1-T2V-1.3B base model & CausVid checkpoints via ${HF_ENDPOINT}..."
mkdir -p wan_models/Wan2.1-T2V-1.3B checkpoints/causvid_1.3b

huggingface-cli download Wan-AI/Wan2.1-T2V-1.3B \
    --local-dir wan_models/Wan2.1-T2V-1.3B \
    --local-dir-use-symlinks False

huggingface-cli download tianweiy/CausVid \
    --local-dir checkpoints/causvid_1.3b \
    --local-dir-use-symlinks False

echo "=============================================================================="
echo "Setup complete!"
echo "Base model:   ${PROJ_ROOT}/wan_models/Wan2.1-T2V-1.3B"
echo "Checkpoints:  ${PROJ_ROOT}/checkpoints/causvid_1.3b"
echo "Inspect checkpoint subfolders with: ls -la ${PROJ_ROOT}/checkpoints/causvid_1.3b"
echo "=============================================================================="
