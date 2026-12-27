#!/bin/sh
# One-time setup: the ONLY step that uses the network. Fetches pinned, checksummed model weights.
set -eu
cd "$(dirname "$0")"; mkdir -p models
get() { # name sha256 url
  if [ ! -f "models/$1" ]; then
    curl -fL --retry 5 -C - -o "models/$1.part" "$3"
    echo "$2  models/$1.part" | shasum -a 256 -c - || { rm -f "models/$1.part"; exit 1; }
    mv "models/$1.part" "models/$1"
  fi
}
if [ ! -x vendor/llama/llama-server ]; then
  T=b13638  # pinned: Homebrew's ggml 0.28.0 fails to compile its Metal shaders on macOS 15.3
  mkdir -p vendor/llama
  curl -fL --retry 5 -o vendor/llama.tgz "https://github.com/ggml-org/llama.cpp/releases/download/$T/llama-$T-bin-macos-arm64.tar.gz"
  echo "39eb218b6bc096a6697427407d19c45969eb9e2f7eb4e1d1bb767f7807746c0a  vendor/llama.tgz" | shasum -a 256 -c -
  tar xzf vendor/llama.tgz -C vendor/llama --strip-components 1 && rm vendor/llama.tgz
fi
UV="$(command -v uv || echo vendor/uv/uv)"
if [ ! -x "$UV" ]; then  # brings its own Python too
  mkdir -p vendor/uv
  curl -fL --retry 5 -o vendor/uv.tgz https://github.com/astral-sh/uv/releases/download/0.12.21/uv-aarch64-apple-darwin.tar.gz
  echo "b88bda573e566ef9bced66b155fe0408626fbbc053aee1c30ba686f0728c9447  vendor/uv.tgz" | shasum -a 256 -c -
  tar xzf vendor/uv.tgz -C vendor/uv --strip-components 1 && rm vendor/uv.tgz
fi
"$UV" sync -q --frozen -p 3.12 --compile-bytecode  # the app cannot write into its own folder, so this is the time to compile
.venv/bin/python -m compileall -q ragme
H=https://huggingface.co
get embed.gguf  950f4a8e5e19477a6d3c26d2f162233c20002c601f75e4b002e3239997821167 $H/gpustack/bge-m3-GGUF/resolve/2d48f1737679ad900d5c26c5aad5410e9c70fdca/bge-m3-Q8_0.gguf
get rerank.gguf a43c7c9b11a4c1517e5bf95151960e1621d1b72f7a493364b01e386cf1aaa1d3 $H/gpustack/bge-reranker-v2-m3-GGUF/resolve/3093af03b1a635e67b084b1d8c03c5f5e020fd05/bge-reranker-v2-m3-Q8_0.gguf
get chat.gguf   df0fd4ee07072c607c29a0a1cb4f98918426cca12f45a2776bdd6ee6d09a4de3 $H/unsloth/gemma-4-E4B-it-qat-GGUF/resolve/8c5a9e4fd5482e2be20fe0bf013b4c262a8f4265/gemma-4-E4B-it-qat-UD-Q4_K_XL.gguf
get draft.gguf  f38ae62962657c7a6303c49bbb147e9ae23634e911cfa532fac0818c2e18b665 $H/ggml-org/gemma-4-E4B-it-GGUF/resolve/8903cb408c7df39cde2ed15fac397e6d7be92951/mtp-gemma-4-E4B-it-Q8_0.gguf
echo "Ready."
