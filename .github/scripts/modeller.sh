#!/bin/bash
# Modelleri arka planda hazirlar; bot bunu beklemeden acilir.
# Bitince $HAZIR_DIR icine "filtre" ve "sohbet" dosyalari koyar, bot onlari gorup modelleri kullanmaya baslar.
mkdir -p "$HAZIR_DIR"

dene() {  # en fazla 3 kez dener
  for n in 1 2 3; do "$@" && return 0; echo "tekrar ($n): $1 $2"; sleep 10; done
  return 1
}

filtreler() {
  dene timeout 600 pip install -q torch --index-url https://download.pytorch.org/whl/cpu
  dene timeout 600 pip install -q transformers pillow
  dene timeout 600 python - <<'PY'
from transformers import pipeline
for tur, ad in (("text-classification", "atasoglu/turkish-base-bert-uncased-offenseval2020_tr"),
                ("image-classification", "Falconsai/nsfw_image_detection"),
                ("image-classification", "AdamCodd/vit-base-nsfw-detector"),
                ("zero-shot-image-classification", "openai/clip-vit-base-patch32")):
    pipeline(tur, model=ad)
PY
  touch "$HAZIR_DIR/filtre"  # olmasa da yazilir: bot yukleyemezse "yuklenemedi" der
  echo "filtreler bitti"
}

sohbet() {
  dene docker run -d --name ollama -p 127.0.0.1:11434:11434 ollama/ollama
  for n in $(seq 30); do curl -sf http://127.0.0.1:11434 >/dev/null && break; sleep 2; done
  dene timeout 1200 docker exec ollama ollama pull batiai/gemma4-26b:iq4 >/tmp/pull.log 2>&1 || { echo "::error::model inmedi"; return 1; }
  dene curl -sf --max-time 600 http://127.0.0.1:11434/api/generate -o /dev/null \
    -d '{"model":"batiai/gemma4-26b:iq4","prompt":"Selam","stream":false,"think":false,"options":{"num_predict":10}}' || { echo "::error::model calismadi"; return 1; }
  dene timeout 900 docker exec ollama ollama pull qwen3-vl:2b-instruct >/tmp/pull2.log 2>&1 || echo "::error::resim modeli inmedi"
  touch "$HAZIR_DIR/sohbet"
  echo "sohbet modeli hazir"
}

filtreler &
[ -e sustur ] || sohbet &
wait
