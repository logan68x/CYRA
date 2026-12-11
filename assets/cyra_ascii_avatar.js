(() => {
  'use strict';
  const RAMP = ' .,:;i1tfLCG08@';
  const clamp01 = value => Math.max(0, Math.min(1, value));
  const smoothstep = value => {
    const t = clamp01(value);
    return t * t * (3 - 2 * t);
  };
  const hash = (x, y, seed = 0) => {
    const value = Math.sin(x * 12.9898 + y * 78.233 + seed * 37.719) * 43758.5453;
    return value - Math.floor(value);
  };

  function parseThemeColor() {
    const raw = getComputedStyle(document.documentElement).getPropertyValue('--jhrz-color') || 'rgb(0,220,235)';
    const values = raw.match(/[\d.]+/g)?.map(Number) || [0, 220, 235];
    return { r: values[0] || 0, g: values[1] || 220, b: values[2] || 235 };
  }

  function initAsciiAvatar() {
    const zone = document.getElementById('esferaZona');
    const canvas = document.getElementById('cyraAsciiCanvas');
    const source = document.querySelector('.cyra-avatar-base');
    if (!zone || !canvas || !source) return;
    const ctx = canvas.getContext('2d', { alpha: true });
    const sampler = document.createElement('canvas');
    const samplerCtx = sampler.getContext('2d', { willReadFrequently: true });
    let pixels = null, imageWidth = 424, imageHeight = 424, lastFrame = 0;

    const prepareSource = () => {
      if (!source.naturalWidth) return;
      imageWidth = source.naturalWidth; imageHeight = source.naturalHeight;
      sampler.width = imageWidth; sampler.height = imageHeight;
      samplerCtx.clearRect(0, 0, imageWidth, imageHeight);
      samplerCtx.drawImage(source, 0, 0, imageWidth, imageHeight);
      pixels = samplerCtx.getImageData(0, 0, imageWidth, imageHeight).data;
    };
    if (source.complete && source.naturalWidth) prepareSource();
    else source.addEventListener('load', prepareSource, { once: true });

    function ensureSize() {
      const rect = canvas.getBoundingClientRect();
      const width = Math.max(1, Math.round(rect.width));
      const height = Math.max(1, Math.round(rect.height));
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
        canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
        canvas.style.width = `${width}px`; canvas.style.height = `${height}px`;
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      return { width, height };
    }

    function pixelAt(x, y) {
      const sx = Math.max(0, Math.min(imageWidth - 1, Math.floor(x)));
      const sy = Math.max(0, Math.min(imageHeight - 1, Math.floor(y)));
      const index = (sy * imageWidth + sx) * 4;
      return { r: pixels[index], g: pixels[index + 1], b: pixels[index + 2], a: pixels[index + 3] };
    }

    function drawCoordinates(width, height, color, time, state) {
      ctx.save();
      ctx.lineWidth = .6;
      ctx.font = `${Math.max(7, width / 72)}px Consolas, monospace`;
      ctx.textAlign = 'center';
      const columns = 18;
      for (let index = 0; index <= columns; index++) {
        const x = index * width / columns;
        const pulse = .07 + .035 * Math.sin(time * .0007 + index * .8);
        ctx.strokeStyle = `rgba(${color.r},${color.g},${color.b},${pulse})`;
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke();
        if (index % 2 === 0) {
          ctx.fillStyle = `rgba(${color.r},${color.g},${color.b},.27)`;
          ctx.fillText(String(index * 12).padStart(3, '0'), x, 11 + (index % 3) * 8);
        }
      }
      const scanY = ((time * (state === 'SPEAKING' ? .00028 : .000095)) % 1) * height;
      const gradient = ctx.createLinearGradient(0, scanY - 28, 0, scanY + 28);
      gradient.addColorStop(0, 'rgba(0,0,0,0)'); gradient.addColorStop(.5, `rgba(${color.r},${color.g},${color.b},.20)`); gradient.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = gradient; ctx.fillRect(0, scanY - 28, width, 56);
      ctx.restore();
      return scanY;
    }

    function drawFrame(time) {
      requestAnimationFrame(drawFrame);
      if (!zone.classList.contains('anim-cyra-ascii') || !pixels || time - lastFrame < 40) return;
      lastFrame = time;
      const { width, height } = ensureSize();
      ctx.clearRect(0, 0, width, height);
      const state = zone.dataset.cyraState || 'MUTED';
      const speaking = state === 'SPEAKING';
      const listening = state === 'LISTENING';
      const thinking = state === 'THINKING';
      const theme = parseThemeColor();
      const scanY = drawCoordinates(width, height, theme, time, state);
      const columns = Math.max(54, Math.min(78, Math.round(width / 6.1)));
      const rows = columns;
      const cellX = width / columns, cellY = height / rows;
      const cycle = .48 + .50 * ((Math.sin(time * .00058 - 1.2) + 1) / 2);
      const speechTick = Math.floor(time / 86);
      const breathSegment = time / 760;
      const breathIndex = Math.floor(breathSegment);
      const breathBlend = smoothstep(breathSegment - breathIndex);
      const breathRandom = hash(breathIndex, 17, 63) * (1 - breathBlend) + hash(breathIndex + 1, 17, 63) * breathBlend;
      const breathWave = speaking ? (.5 + .5 * Math.sin(time * (.0036 + breathRandom * .0017) + Math.sin(time * .0011) * .7)) : 0;
      const breathStrength = speaking ? (.55 + breathRandom * .45) * breathWave : 0;
      const breathScaleX = 1 + breathStrength * .018;
      const breathScaleY = 1 + breathStrength * .032;
      const breathLift = -breathStrength * height * .009;
      const breathSway = speaking ? Math.sin(time * .0023 + breathRandom * 4) * width * .004 : 0;
      const thoughtShift = listening ? Math.sin(time * .0011) * 1.8 : (thinking ? Math.sin(time * .0008) * 2.5 : 0);
      ctx.font = `600 ${Math.max(6.5, cellY * 1.18)}px Consolas, "Courier New", monospace`;
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';

      for (let row = 0; row < rows; row++) {
        const rowNoise = hash(row, speechTick, 31);
        const rowShift = speaking && rowNoise > .58 ? (hash(row, speechTick, 47) - .5) * 3.6 : thoughtShift;
        for (let col = 0; col < columns; col++) {
          const sx = (col + .5) / columns * imageWidth;
          const sy = (row + .5) / rows * imageHeight;
          const pixel = pixelAt(sx, sy);
          if (pixel.a < 22) continue;
          const stableNoise = hash(col, row, 9);
          const normalizedY = sy / imageHeight;
          const bottomProgress = clamp01((normalizedY - .66) / .34);
          const bottomFade = 1 - smoothstep(bottomProgress);
          const dissolveDrift = .10 * Math.sin(time * .00125 + col * .73 + row * .19);
          const dissolveLimit = clamp01(bottomFade + dissolveDrift * bottomProgress);
          if (bottomProgress > 0 && hash(col, row, Math.floor(time / 520)) > dissolveLimit) continue;
          const distanceToScan = Math.abs((row + .5) * cellY - scanY);
          const scanBoost = Math.max(0, 1 - distanceToScan / 36);
          let visibility = Math.min(1, cycle + scanBoost * .42);
          if (speaking) visibility = Math.min(1, .76 + hash(col, row, speechTick) * .34);
          if (stableNoise > visibility) continue;
          const luminance = (pixel.r * .2126 + pixel.g * .7152 + pixel.b * .0722) / 255;
          const intensity = Math.min(1, .18 + luminance * .82 + scanBoost * .18);
          const charIndex = Math.min(RAMP.length - 1, Math.floor(intensity * (RAMP.length - 1)));
          const character = speaking && hash(col, row, speechTick + 90) > .93 ? String((col + row + speechTick) % 10) : RAMP[charIndex];
          const isEye = sy > 130 && sy < 173 && sx > 135 && sx < 266 && pixel.r > 105 && pixel.g > 45 && pixel.b < 100;
          const baseAlpha = bottomProgress > 0 ? Math.max(.04, bottomFade) : 1;
          const alpha = Math.min(.95, (.25 + intensity * .62 + scanBoost * .2) * baseAlpha);
          ctx.fillStyle = isEye ? `rgba(255,145,28,${Math.min(1,alpha+.2)})` : `rgba(${theme.r},${theme.g},${theme.b},${alpha})`;
          const randomX = speaking ? (hash(col, row, speechTick) - .5) * 1.6 : 0;
          const randomY = speaking ? (hash(row, col, speechTick + 4) - .5) * 1.1 : 0;
          const baseX = (col + .5) * cellX + rowShift + randomX;
          const baseY = (row + .5) * cellY + randomY;
          const drawX = width * .5 + (baseX - width * .5) * breathScaleX + breathSway;
          const drawY = height * .52 + (baseY - height * .52) * breathScaleY + breathLift;
          ctx.fillText(character, drawX, drawY);
        }
      }
    }
    requestAnimationFrame(drawFrame);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initAsciiAvatar);
  else initAsciiAvatar();
})();
