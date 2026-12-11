(() => {
  'use strict';
  const zone = document.getElementById('esferaZona');
  const canvas = document.getElementById('cyraDigitalBrainCanvas');
  if (!zone || !canvas) return;
  const ctx = canvas.getContext('2d', { alpha: true });
  const particles = [];
  const prefersReducedMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let width = 420, height = 420, dpr = 1, last = 0;

  const insideBrain = (x, y) => {
    const left = ((x - .38) / .265) ** 2 + ((y - .49) / .34) ** 2 < 1;
    const right = ((x - .62) / .265) ** 2 + ((y - .49) / .34) ** 2 < 1;
    const crown = ((x - .50) / .34) ** 2 + ((y - .34) / .25) ** 2 < 1;
    const lower = ((x - .50) / .25) ** 2 + ((y - .66) / .20) ** 2 < 1;
    return (left || right || crown || lower) && y > .16 && y < .84 && x > .14 && x < .86;
  };

  function makeParticle() {
    let x = .5, y = .5;
    for (let attempt = 0; attempt < 40; attempt++) {
      x = .16 + Math.random() * .68; y = .17 + Math.random() * .65;
      if (insideBrain(x, y)) break;
    }
    const angle = Math.random() * Math.PI * 2;
    return { x, y, vx: Math.cos(angle) * (.018 + Math.random() * .024), vy: Math.sin(angle) * (.018 + Math.random() * .024), size: .75 + Math.random() * 1.45, hue: Math.random() * 85, pulse: Math.random() * Math.PI * 2 };
  }

  function ensureParticles() {
    const desired = width < 340 ? 72 : 108;
    while (particles.length < desired) particles.push(makeParticle());
    if (particles.length > desired) particles.length = desired;
  }

  function ensureSize() {
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) return false;
    dpr = Math.min(devicePixelRatio || 1, 1.6);
    width = Math.round(rect.width); height = Math.round(rect.height);
    const pixelWidth = Math.round(width * dpr), pixelHeight = Math.round(height * dpr);
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
      canvas.width = pixelWidth; canvas.height = pixelHeight;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ensureParticles();
    }
    return true;
  }

  function brainPath() {
    const path = new Path2D(), x = width, y = height;
    path.moveTo(.50*x,.82*y);
    path.bezierCurveTo(.42*x,.86*y,.34*x,.80*y,.32*x,.73*y);
    path.bezierCurveTo(.20*x,.72*y,.15*x,.62*y,.19*x,.53*y);
    path.bezierCurveTo(.11*x,.45*y,.17*x,.33*y,.26*x,.30*y);
    path.bezierCurveTo(.26*x,.20*y,.39*x,.14*y,.50*x,.22*y);
    path.bezierCurveTo(.61*x,.14*y,.74*x,.20*y,.74*x,.30*y);
    path.bezierCurveTo(.83*x,.33*y,.89*x,.45*y,.81*x,.53*y);
    path.bezierCurveTo(.85*x,.62*y,.80*x,.72*y,.68*x,.73*y);
    path.bezierCurveTo(.66*x,.80*y,.58*x,.86*y,.50*x,.82*y);
    path.closePath();
    return path;
  }

  function stateSettings(state, time) {
    if (state === 'SPEAKING') return { speed: 2.85, size: 1.75, alpha: .98, hue: (time * .16) % 360, link: 54 };
    if (state === 'THINKING') return { speed: 1.28, size: 1.30, alpha: .92, hue: 245 + Math.sin(time * .001) * 38, link: 62 };
    if (state === 'LISTENING') return { speed: .62, size: 1.02, alpha: .82, hue: 183, link: 50 };
    return { speed: .18, size: .74, alpha: .40, hue: 194, link: 42 };
  }

  function drawBrainStructure(path, state, time) {
    const speaking = state === 'SPEAKING', thinking = state === 'THINKING';
    const gradient = ctx.createLinearGradient(width*.2, height*.2, width*.8, height*.8);
    gradient.addColorStop(0, speaking ? 'rgba(255,64,184,.86)' : 'rgba(70,235,255,.82)');
    gradient.addColorStop(.5, thinking ? 'rgba(190,78,255,.92)' : 'rgba(101,125,255,.56)');
    gradient.addColorStop(1, speaking ? 'rgba(255,191,52,.72)' : 'rgba(210,81,255,.62)');
    ctx.save();
    ctx.strokeStyle = gradient; ctx.lineWidth = speaking ? 2.2 : 1.35;
    ctx.shadowColor = speaking ? '#ff45b8' : '#45e7ff'; ctx.shadowBlur = speaking ? 20 : 12;
    ctx.stroke(path);
    ctx.clip(path);
    ctx.globalAlpha = .16;
    ctx.strokeStyle = gradient; ctx.lineWidth = .75; ctx.shadowBlur = 0;
    const lobes = [
      [.50,.22,.50,.82], [.35,.23,.31,.72], [.65,.23,.69,.72],
      [.22,.43,.78,.43], [.19,.57,.81,.57], [.28,.70,.72,.70]
    ];
    for (const [x1,y1,x2,y2] of lobes) { ctx.beginPath(); ctx.moveTo(x1*width,y1*height); ctx.bezierCurveTo((x1+.10)*width,(y1+.08)*height,(x2-.10)*width,(y2-.08)*height,x2*width,y2*height); ctx.stroke(); }
    const sweep = ((time * (speaking ? .00075 : .00022)) % 1) * height;
    const scan = ctx.createLinearGradient(0,sweep-28,0,sweep+28); scan.addColorStop(0,'transparent'); scan.addColorStop(.5,speaking?'rgba(255,84,190,.16)':'rgba(73,231,255,.11)'); scan.addColorStop(1,'transparent');
    ctx.fillStyle=scan;ctx.fillRect(0,sweep-28,width,56);
    ctx.restore();
  }

  function frame(time) {
    requestAnimationFrame(frame);
    if (!zone.classList.contains('anim-digital-brain') || !ensureSize()) { last = time; return; }
    const dt = Math.min(.034, Math.max(.001, (time - (last || time)) / 1000)); last = time;
    const state = zone.dataset.cyraState || 'MUTED', settings = stateSettings(state, time);
    const motion = prefersReducedMotion ? .12 : settings.speed;
    ctx.clearRect(0,0,width,height);
    const path = brainPath(); drawBrainStructure(path,state,time);
    ctx.save(); ctx.clip(path);

    for (const p of particles) {
      const nx = p.x + p.vx * dt * motion, ny = p.y + p.vy * dt * motion;
      if (insideBrain(nx, ny)) { p.x = nx; p.y = ny; }
      else { p.vx *= -.92; p.vy *= -.92; p.vx += (Math.random()-.5)*.01; p.vy += (Math.random()-.5)*.01; }
    }

    for (let i=0;i<particles.length;i++) {
      const a=particles[i];
      for (let j=i+1;j<particles.length;j++) {
        const b=particles[j], dx=(a.x-b.x)*width, dy=(a.y-b.y)*height, distance=Math.hypot(dx,dy);
        if (distance>settings.link) continue;
        const hue=(settings.hue+(a.hue+b.hue)*.22)%360;
        ctx.strokeStyle=`hsla(${hue},92%,66%,${(1-distance/settings.link)*(state==='SPEAKING'?.26:.13)})`;
        ctx.lineWidth=state==='SPEAKING'?.72:.45;ctx.beginPath();ctx.moveTo(a.x*width,a.y*height);ctx.lineTo(b.x*width,b.y*height);ctx.stroke();
      }
    }

    for (const p of particles) {
      const pulse=.72+.28*Math.sin(time*(state==='SPEAKING'?.012:.003)+p.pulse);
      const radius=p.size*settings.size*pulse*(state==='SPEAKING' ? 1+Math.random()*.34 : 1);
      const hue=(settings.hue+p.hue+(state==='SPEAKING'?time*.035:0))%360;
      ctx.fillStyle=`hsla(${hue},96%,${state==='SPEAKING'?68:64}%,${settings.alpha})`;
      ctx.shadowColor=`hsl(${hue},96%,64%)`;ctx.shadowBlur=state==='SPEAKING'?15:7;
      ctx.beginPath();ctx.arc(p.x*width,p.y*height,radius,0,Math.PI*2);ctx.fill();
    }
    ctx.restore();
  }
  requestAnimationFrame(frame);
})();
