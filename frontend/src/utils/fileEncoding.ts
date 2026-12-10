const IMAGE_EXTENSION_RE = /\.(png|jpe?g|webp)$/i;

export function isImageFile(file: File): boolean {
  if (file.type.startsWith('image/')) {
    return true;
  }
  return IMAGE_EXTENSION_RE.test(file.name);
}

export function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        resolve(reader.result);
      } else {
        reject(new Error(`Unable to read image file "${file.name}".`));
      }
    };
    reader.onerror = () => {
      reject(new Error(`Failed to read image file "${file.name}".`));
    };
    reader.readAsDataURL(file);
  });
}
