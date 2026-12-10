const IMAGE_EXTENSION_RE = /\.(png|jpe?g|webp)$/i;
const LOCAL_PATH_PREFIX_RE = /^(?:file:\/\/|\/|~\/|[A-Za-z]:[\\/])/;

export function isImageFile(file: File): boolean {
  if (file.type.startsWith('image/')) {
    return true;
  }
  return IMAGE_EXTENSION_RE.test(file.name);
}

export function extractLocalImagePathsFromText(rawText: string): string[] {
  const lines = rawText
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0 && !line.startsWith('#'));

  if (lines.length === 0) {
    return [];
  }

  const normalized: string[] = [];
  for (const line of lines) {
    const unquoted = line.replace(/^['"]|['"]$/g, '');
    if (
      !LOCAL_PATH_PREFIX_RE.test(unquoted) ||
      !IMAGE_EXTENSION_RE.test(unquoted)
    ) {
      return [];
    }
    normalized.push(unquoted);
  }
  return normalized;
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
