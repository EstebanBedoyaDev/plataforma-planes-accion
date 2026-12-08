import { Loader, Stack, Text } from '@mantine/core'
import { useEffect, useRef, useState } from 'react'

/** Páginas que se dibujan como máximo (un documento largo se descarga para verlo entero). */
const MAX_PAGES = 10

/**
 * Vista previa de un PDF dibujado en canvas con pdfjs-dist (carga diferida), sin iframe ni object: la CSP no cambia.
 * El worker se sirve desde un recurso propio (`script-src 'self'`); sin WebAssembly ni XFA. pdfjs 6 ya no compila
 * funciones con eval, y la CSP de producción tampoco lo permitiría.
 */
export function PdfPreview({ data }: { data: Blob }) {
  const box = useRef<HTMLDivElement>(null)
  const [state, setState] = useState<{ loading: boolean; pages: number; error: boolean }>({
    loading: true,
    pages: 0,
    error: false,
  })

  useEffect(() => {
    let cancelled = false
    const holder = box.current
    let destroy: (() => void) | null = null
    void (async () => {
      try {
        const [pdfjs, worker] = await Promise.all([
          import('pdfjs-dist'),
          import('pdfjs-dist/build/pdf.worker.min.mjs?url'),
        ])
        pdfjs.GlobalWorkerOptions.workerSrc = worker.default
        const task = pdfjs.getDocument({
          data: new Uint8Array(await data.arrayBuffer()),
          useWasm: false,
          enableXfa: false,
          isOffscreenCanvasSupported: false,
        })
        destroy = () => void task.destroy()
        const doc = await task.promise
        if (cancelled || !holder) return
        holder.replaceChildren()
        const width = holder.clientWidth || 600
        const ratio = window.devicePixelRatio || 1
        for (let n = 1; n <= Math.min(doc.numPages, MAX_PAGES); n++) {
          const page = await doc.getPage(n)
          if (cancelled) return
          const base = page.getViewport({ scale: 1 })
          const viewport = page.getViewport({ scale: (width / base.width) * ratio })
          const canvas = document.createElement('canvas')
          canvas.width = Math.floor(viewport.width)
          canvas.height = Math.floor(viewport.height)
          canvas.style.width = '100%'
          canvas.style.border = '1px solid var(--mantine-color-gray-3)'
          canvas.setAttribute('aria-label', `Página ${n}`)
          holder.appendChild(canvas)
          await page.render({ canvas, viewport }).promise
        }
        if (!cancelled) setState({ loading: false, pages: doc.numPages, error: false })
      } catch {
        if (!cancelled) setState({ loading: false, pages: 0, error: true })
      }
    })()
    return () => {
      cancelled = true
      destroy?.()
    }
  }, [data])

  return (
    <Stack gap="xs">
      {state.loading && <Loader size="sm" aria-label="Cargando vista previa" />}
      {state.error && (
        <Text size="sm" c="dimmed">
          No se pudo mostrar la vista previa. Descarga el archivo para verlo.
        </Text>
      )}
      <Stack gap="xs" ref={box} data-testid="pdf-preview" />
      {state.pages > MAX_PAGES && (
        <Text size="xs" c="dimmed">
          Se muestran las primeras {MAX_PAGES} de {state.pages} páginas. Descarga el archivo para verlo completo.
        </Text>
      )}
    </Stack>
  )
}
