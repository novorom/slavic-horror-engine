# Slavic Horror Engine
Genera cuentos eslavos ilustrados en español. La versión local usa SD-Turbo
y la voz española Piper sin claves ni créditos de imagen o narración.
El guion normal sigue usando la configuración Gemini existente.

## Ensayo local, sin publicar
Instala `ffmpeg` y ejecuta `python -m pip install -r requirements.txt`.
Con `FOLKLORE_STORY_FILE=/ruta/story.json python main.py` puedes reutilizar un
guion y producir un vídeo local sin llamar a Gemini. `FOLKLORE_SETTINGS_FILE`
permite usar configuración y directorios de prueba separados. `main.py` no publica.

Los pesos públicos de SD-Turbo, el clasificador y la voz de Piper se descargan
al primer uso. Usa `FOLKLORE_IMAGE_MODEL_DIR`, `FOLKLORE_IMAGE_SCREEN_DIR`
y `FOLKLORE_PIPER_MODEL_DIR` si ya están en disco. Revisa la licencia de
SD-Turbo antes de cambiar el fin no comercial. Usa un entorno compatible con
PyTorch CPU y bfloat16; el runner actual usa Ubuntu x86_64, Python 3.11.

La apertura, cada escena y el cierre tienen ilustraciones propias. Si hay una
imagen ilegible, vacía, repetida, que no pasa el clasificador, o falta una voz,
la generación falla y no entrega un vídeo nuevo. El archivo definitivo se
guarda después de comparar dos muestras de cada diapositiva codificada
con la ilustración esperada.
