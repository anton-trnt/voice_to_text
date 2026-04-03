import whisper
import os
import gc
import warnings
warnings.filterwarnings("ignore")

# ============== НАСТРОЙКИ ==============
AUDIO_FILE = "evening_first_2min.mp3"
OUTPUT_FILE = "transcript.txt"
MODEL_SIZE = "medium"
# ======================================

def format_time(seconds):
    """Форматирует время в HH:MM:SS.mmm"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60
    return f"{hours:02d}:{minutes:02d}:{secs:06.3f}"

def cleanup():
    """Принудительная очистка памяти"""
    gc.collect()
    
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        torch._C._jit_clear_class_registry()
    except:
        pass

# Проверяем ffmpeg
if not os.path.exists("ffmpeg.exe"):
    print("❌ ffmpeg.exe не найден!")
    exit(1)

if not os.path.exists(AUDIO_FILE):
    print(f"❌ Файл {AUDIO_FILE} не найден!")
    exit(1)

print("="*60)
print("🎙️ ТРАНСКРИПЦИЯ АУДИО")
print("="*60)

# Загружаем модель
print(f"\n📥 Загрузка модели Whisper ({MODEL_SIZE})...")
model = whisper.load_model(MODEL_SIZE)
print("✅ Whisper загружен")

# Транскрипция
print(f"\n🔄 Транскрипция аудио...\n")
result = model.transcribe(
    AUDIO_FILE,
    language="ru",
    fp16=False,
    verbose=False
)

# Сохраняем результат
print(f"\n💾 Сохранение результата...")
with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
    for segment in result["segments"]:
        start = format_time(segment["start"])
        end = format_time(segment["end"])
        text = segment["text"].strip()
        line = f"[{start} --> {end}] {text}\n"
        f.write(line)
        print(line.strip())

# Очистка ресурсов
print(f"\n🧹 Очистка ресурсов...")
del result
del model
cleanup()

print("\n" + "="*60)
print(f"✅ ГОТОВО!")
print(f"📄 Результат: {OUTPUT_FILE}")
print("="*60)