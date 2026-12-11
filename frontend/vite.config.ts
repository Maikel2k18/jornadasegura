import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    // Sin mapas de código fuente en producción: no regalamos el código legible.
    sourcemap: false,
    // Todo en ficheros propios (nada en línea) para cumplir la CSP estricta del gateway.
    assetsInlineLimit: 0,
  },
});
