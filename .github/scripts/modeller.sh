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

ollama_ac() {
  docker rm -f ollama >/dev/null 2>&1
  docker run -d --name ollama -v ollama:/root/.ollama -p 127.0.0.1:11434:11434 ollama/ollama
  for n in $(seq 30); do curl -sf http://127.0.0.1:11434 >/dev/null && return 0; sleep 2; done
  return 1
}

indir() {  # inene kadar dener, yarida kalan indirme kaldigi yerden surer
  until timeout 900 docker exec ollama ollama pull "$1" >/tmp/pull.log 2>&1; do
    echo "$(date +%T) $1 inmedi: $(tail -c 300 /tmp/pull.log | tr '\r\n' '  ')"
    curl -sf http://127.0.0.1:11434 >/dev/null || ollama_ac
    sleep 15
  done
  echo "$(date +%T) $1 indi"
}

sohbet() {
  M=batiai/gemma4-26b:iq4
  until ollama_ac; do echo "ollama acilmadi"; sleep 10; done
  indir $M
  n=0
  until [ "$(curl -s --max-time 400 http://127.0.0.1:11434/api/generate -o /tmp/ilk.json -w '%{http_code}' \
    -d "{\"model\":\"$M\",\"prompt\":\"Selam\",\"stream\":false,\"think\":false,\"options\":{\"num_predict\":10}}")" = 200 ]; do
    n=$((n + 1)); echo "$(date +%T) model calismadi ($n): $(head -c 300 /tmp/ilk.json) | $(free -m | awk 'NR==2{print "bos",$7}')"
    rm -f /tmp/ilk.json
    [ $((n % 2)) = 0 ] && { docker logs --tail 5 ollama 2>&1 | cut -c1-300; ollama_ac; }
    sleep 15
  done
  touch "$HAZIR_DIR/sohbet"
  echo "$(date +%T) sohbet modeli hazir"
  indir qwen3-vl:2b-instruct  # sohbet bunu beklemez
  touch "$HAZIR_DIR/resim"
}

filtreler &
[ -e sustur ] || sohbet &
wait
