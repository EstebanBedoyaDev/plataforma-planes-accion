/** Para buscar sin distinguir tildes ni mayúsculas: «Fínca Ñ» → «finca n». */
export function normalizeText(text: string): string {
  return text.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()
}
