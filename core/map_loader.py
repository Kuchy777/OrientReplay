from PIL import Image
import os

def load_map(map_path):
    
    
    if not os.path.exists(map_path):
        raise FileNotFoundError(f"Nie znaleziono pliku: {map_path}")

    SUPPORTED_FORMATS = [".png", ".jpg", ".jpeg"]

    
    if not os.path.splitext(map_path)[1].lower() in SUPPORTED_FORMATS:
        raise ValueError(f"Nieobsługiwany format pliku: {map_path}. Obsługiwane formaty: {SUPPORTED_FORMATS}")

    image = Image.open(map_path)
    
    return {

        "image": image,    
        "width": image.width,   
        "height": image.height,   
        "path": map_path  

    }