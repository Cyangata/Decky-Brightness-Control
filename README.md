# Decky Brightness Control (v1.0.0)

Plugin para **Decky Loader** que permite controlar el brillo de televisores, monitores y pantallas externas mediante **DDC/CI (`ddcutil`)** en dispositivos que no sean una Steam Deck (PC de escritorio, HTPC, Bazzite, SteamOS, ChimeraOS, etc.), colocando el deslizador de brillo **directamente encima de los deslizadores de sonido y micrófono en el menú de Ajustes Rápidos (QAM)**, igual que en la Steam Deck original.

> **Nota honesta sobre este proyecto:**  
> Este proyecto se hizo **de principio a fin con vibecoding**. Yo solo soy una jugadora que no quería quemarse los ojos por las noches (xD). Si te sirve para bajar el brillo del monitor o la tele desde el sillón con el mando sin quedarte ciega a las 3 de la mañana, ¡misión cumplida! XD

---

## ¿Qué hace este plugin?

- **Integración nativa en Ajustes Rápidos (QAM):** En lugar de obligarte a entrar siempre a la pestaña de plugins de Decky, inyecta la sección de **Brillo** justo encima de los deslizadores de **Volumen** y **Micrófono** dentro del menú de Ajustes Rápidos de Steam, igual que en una Steam Deck real.
- **Navegación 100% compatible con mando:** Usa los propios componentes nativos de SteamOS (`PanelSection`, `SliderField`) y el título traducido del sistema, así que funciona perfecto con la cruceta/joystick y con temas de CSS Loader.
- **Control estable por DDC/CI (`ddcutil`):**
  - Agrupa automáticamente los movimientos rápidos del deslizador para no saturar el bus I2C y aplicar siempre el valor final exacto.
  - Reintenta ante errores temporales del monitor/TV y evita conflictos de librerías con Decky Loader.
  - Soporta múltiples monitores o televisores (con un deslizador unificado o uno individual por pantalla).
- **Seguro y resiliente:** Incluye `ErrorBoundary` y limpieza completa al desactivarse para no romper nunca el QAM de Steam.

---

## Requisitos

1. **Decky Loader** (v3.0 o superior).
2. **`ddcutil`** instalado en el sistema:
   - En **Bazzite** suele venir preinstalado.
   - En otras distribuciones:
     - Arch / SteamOS / CachyOS: `sudo pacman -S ddcutil`
     - Fedora: `sudo dnf install ddcutil`
     - Ubuntu / Debian: `sudo apt install ddcutil`
3. **DDC/CI activado** en el menú físico (OSD) de tu monitor o televisor.

---

## Cómo instalarlo

### Opción fácil (desde el archivo `.zip` en Decky)

1. Descarga el archivo **`Decky Brightness Control.zip`** desde este repositorio (o desde *Releases*).
2. En Modo Juego / Big Picture abre el menú de **Decky Loader** (icono del enchufe).
3. Entra a **Configuración** (engranaje) y activa el **Modo desarrollador** (*Developer Mode*).
4. Ve a la pestaña **Desarrollador** y elige **Instalar plugin desde archivo ZIP** (*Install Plugin from ZIP*).
5. Selecciona **`Decky Brightness Control.zip`** y confirma.

---

## Cómo se usa

1. Abre el **Menú de Acceso Rápido (QAM)** (`...` o `Steam + A` / `Guía + A`) y entra en la pestaña de **Ajustes Rápidos** (el icono del engranaje).
2. Verás el deslizador de **Brillo** directamente **encima de los deslizadores de Sonido y Micrófono**.
3. Mueve el brillo con la cruceta o el joystick como si fuera una Steam Deck original.

### Configuración adicional (opcional)

Si entras a **Decky Brightness Control** dentro de la pestaña de plugins de Decky, puedes ajustar:

- **Mostrar encima de Sonido y Mic (QAM):** Activa o desactiva la inyección en Ajustes Rápidos.
- **Deslizador unificado:** Controla todas tus pantallas externas juntas con un solo deslizador o sepáralas en un deslizador por monitor.
- **Ocultar si no hay pantallas / si hay brillo nativo:** Mantiene limpio el QAM si no hay monitores DDC/CI conectados.
- **Salto del deslizador (`1%`, `2%`, `5%`, `10%`):** Ajusta qué tan rápido cambia el brillo con el mando.
- **Velocidad DDC/CI (`0.2x` a `1.5x`):** Útil si tienes una TV o monitor lento que ignora comandos muy seguidos.
- **Brillo mínimo y máximo:** Por ejemplo, fijar un mínimo de `5%` o `10%` si tu monitor se apaga demasiado al `0%`.
- **Volver a escanear pantallas y diagnóstico:** Muestra si `ddcutil`, los buses `/dev/i2c-*` y la integración en el QAM están activos.

---

## Solución de problemas rápida

- **No aparece ninguna pantalla:** Revisa en el menú propio del monitor/TV que **DDC/CI** esté en `Activado` (*On*) y pulsa **Volver a escanear pantallas** dentro del plugin.
- **El brillo tarda o salta en una TV:** Sube la **Velocidad DDC/CI** a `Seguro (1.0x)` o `Estricto / TVs (1.5x)`.

---

## Compilar y empaquetar desde el código fuente

```bash
npm install
npm run typecheck
npm run build
npm run test:frontend
npm run test:backend
npm run package
```

Esto generará y validará automáticamente el archivo `Decky Brightness Control.zip`.

## Licencia

MIT — ver [LICENSE](LICENSE).
