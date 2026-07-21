import { useEffect, useRef } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";

/*
 * A real anatomical brain mesh with an active neural network layered over it.
 * The mesh provides the cerebral folds, cerebellum and brain stem; points,
 * cross-hemisphere links and travelling pulses make the medical-AI idea live.
 */

function makeGlowTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 64;
  const context = canvas.getContext("2d");
  const gradient = context.createRadialGradient(32, 32, 0, 32, 32, 32);
  gradient.addColorStop(0, "rgba(255,255,255,1)");
  gradient.addColorStop(0.32, "rgba(255,220,180,0.76)");
  gradient.addColorStop(1, "rgba(255,150,80,0)");
  context.fillStyle = gradient;
  context.fillRect(0, 0, 64, 64);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

export default function BrainBackground() {
  const mountRef = useRef(null);

  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return undefined;

    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: "high-performance" });
    } catch {
      return undefined;
    }

    let width = mount.clientWidth || window.innerWidth;
    let height = mount.clientHeight || window.innerHeight;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, width < 760 ? 1.3 : 1.75));
    renderer.setSize(width, height);
    mount.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x070302);
    scene.fog = new THREE.FogExp2(0x070302, 0.016);

    const camera = new THREE.PerspectiveCamera(43, width / height, 0.1, 100);
    camera.position.set(0, 0, 15);

    const brainGroup = new THREE.Group();
    brainGroup.rotation.set(0.08, -0.34, 0.03);
    scene.add(brainGroup);

    const warmLight = new THREE.PointLight(0xff9b56, 21, 28, 2);
    warmLight.position.set(-5, 6, 8);
    scene.add(warmLight);
    const rimLight = new THREE.PointLight(0xff5425, 14, 25, 2);
    rimLight.position.set(6, -2, -7);
    scene.add(rimLight);
    scene.add(new THREE.AmbientLight(0x4d190b, 1.6));

    const composer = new EffectComposer(renderer);
    composer.addPass(new RenderPass(scene, camera));
    const bloom = new UnrealBloomPass(new THREE.Vector2(width, height), 0.85, 0.5, 0.2);
    composer.addPass(bloom);
    composer.addPass(new OutputPass());

    const disposables = [];
    const texture = makeGlowTexture();
    disposables.push(texture);
    // Three slow internal memory cores give the network depth and a readable
    // rhythm: ingest, retain, reason. They stay behind the anatomical mesh.
    const coreSpecs = [
      { position: [-1.8, 1.2, -0.8], color: 0xffc47f, scale: 2.5, phase: 0 },
      { position: [1.55, 0.35, -1.1], color: 0xff7838, scale: 2.9, phase: 2.1 },
      { position: [0.25, -1.7, -0.6], color: 0xffa14f, scale: 2.2, phase: 4.2 },
    ];
    const neuralCores = coreSpecs.map((spec) => {
      const material = new THREE.SpriteMaterial({
        map: texture,
        color: spec.color,
        transparent: true,
        opacity: 0.1,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      });
      const sprite = new THREE.Sprite(material);
      sprite.position.set(...spec.position);
      sprite.scale.setScalar(spec.scale);
      sprite.userData.phase = spec.phase;
      brainGroup.add(sprite);
      disposables.push(material);
      return sprite;
    });
    const colors = {
      gold: new THREE.Color(0xffbf7c),
      ember: new THREE.Color(0xf26c32),
      white: new THREE.Color(0xfff1dc),
    };
    let network = null;
    let model = null;
    let disposed = false;

    const loader = new GLTFLoader();
    loader.load(
      "/brain.glb",
      (gltf) => {
        if (disposed) return;

        gltf.scene.traverse((object) => {
          if (!object.isMesh) return;
          const geometry = object.geometry.clone();
          geometry.computeVertexNormals();
          geometry.computeBoundingBox();
          const size = geometry.boundingBox.getSize(new THREE.Vector3());
          const center = geometry.boundingBox.getCenter(new THREE.Vector3());
          const scale = 9.2 / Math.max(size.x, size.y, size.z);
          geometry.translate(-center.x, -center.y, -center.z);
          geometry.scale(scale, scale, scale);
          geometry.computeVertexNormals();
          object.geometry = geometry;
          object.material = new THREE.MeshStandardMaterial({
            color: 0xc94b25,
            emissive: 0x2a0802,
            emissiveIntensity: 0.8,
            roughness: 0.82,
            metalness: 0.04,
            transparent: true,
            opacity: 0.33,
            depthWrite: false,
            side: THREE.DoubleSide,
          });
          disposables.push(geometry, object.material);
        });

        model = gltf.scene;
        brainGroup.add(model);

        const mesh = model.getObjectByProperty("isMesh", true);
        const position = mesh?.geometry?.attributes?.position;
        if (!position) return;

        const count = width < 760 ? 150 : 250;
        const nodes = [];
        const used = new Set();
        while (nodes.length < count && used.size < position.count) {
          const index = Math.floor(Math.random() * position.count);
          if (used.has(index)) continue;
          used.add(index);
          nodes.push(new THREE.Vector3().fromBufferAttribute(position, index));
        }

        const edges = [];
        const adjacency = Array.from({ length: nodes.length }, () => []);
        const edgeSet = new Set();
        const connect = (a, b) => {
          const key = a < b ? `${a}:${b}` : `${b}:${a}`;
          if (edgeSet.has(key)) return;
          edgeSet.add(key);
          adjacency[a].push(edges.length);
          adjacency[b].push(edges.length);
          edges.push([a, b]);
        };

        for (let i = 0; i < nodes.length; i++) {
          const closest = [];
          for (let j = 0; j < nodes.length; j++) {
            if (i !== j) closest.push([nodes[i].distanceToSquared(nodes[j]), j]);
          }
          closest.sort((a, b) => a[0] - b[0]);
          closest.slice(0, 3).forEach(([, j]) => connect(i, j));
        }

        // Deliberate corpus-callosum-like routes between the two hemispheres.
        for (let i = 0; i < nodes.length; i += 6) {
          if (nodes[i].x > 0) continue;
          let match = -1;
          let score = Infinity;
          for (let j = 0; j < nodes.length; j++) {
            if (nodes[j].x <= 0) continue;
            const candidate = Math.abs(nodes[i].y - nodes[j].y) + Math.abs(nodes[i].z - nodes[j].z);
            if (candidate < score) {
              score = candidate;
              match = j;
            }
          }
          if (match >= 0) connect(i, match);
        }

        const linePositions = new Float32Array(edges.length * 6);
        const lineColors = new Float32Array(edges.length * 6);
        edges.forEach(([a, b], index) => {
          linePositions.set(nodes[a].toArray(), index * 6);
          linePositions.set(nodes[b].toArray(), index * 6 + 3);
          lineColors.set(colors.gold.toArray(), index * 6);
          lineColors.set(colors.ember.toArray(), index * 6 + 3);
        });
        const lineGeometry = new THREE.BufferGeometry();
        lineGeometry.setAttribute("position", new THREE.BufferAttribute(linePositions, 3));
        lineGeometry.setAttribute("color", new THREE.BufferAttribute(lineColors, 3));
        const lineMaterial = new THREE.LineBasicMaterial({
          vertexColors: true,
          transparent: true,
          opacity: 0.42,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
        });
        brainGroup.add(new THREE.LineSegments(lineGeometry, lineMaterial));
        disposables.push(lineGeometry, lineMaterial);

        const nodePositions = new Float32Array(nodes.length * 3);
        const nodeColors = new Float32Array(nodes.length * 3);
        nodes.forEach((node, index) => {
          nodePositions.set(node.toArray(), index * 3);
          nodeColors.set((node.x < 0 ? colors.gold : colors.ember).toArray(), index * 3);
        });
        const nodeGeometry = new THREE.BufferGeometry();
        nodeGeometry.setAttribute("position", new THREE.BufferAttribute(nodePositions, 3));
        nodeGeometry.setAttribute("color", new THREE.BufferAttribute(nodeColors, 3));
        const nodeMaterial = new THREE.PointsMaterial({
          size: 0.25,
          map: texture,
          vertexColors: true,
          transparent: true,
          opacity: 0.96,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
        });
        brainGroup.add(new THREE.Points(nodeGeometry, nodeMaterial));
        disposables.push(nodeGeometry, nodeMaterial);

        const signalCount = width < 760 ? 18 : 30;
        const signalGeometry = new THREE.BufferGeometry();
        const signalPositions = new Float32Array(signalCount * 3);
        const signalColors = new Float32Array(signalCount * 3);
        const signals = Array.from({ length: signalCount }, (_, index) => {
          signalColors.set((index % 3 === 0 ? colors.white : colors.gold).toArray(), index * 3);
          return { edge: Math.floor(Math.random() * edges.length), progress: Math.random(), speed: 0.42 + Math.random() * 0.8 };
        });
        signalGeometry.setAttribute("position", new THREE.BufferAttribute(signalPositions, 3));
        signalGeometry.setAttribute("color", new THREE.BufferAttribute(signalColors, 3));
        const signalMaterial = new THREE.PointsMaterial({
          size: 0.52,
          map: texture,
          vertexColors: true,
          transparent: true,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
        });
        brainGroup.add(new THREE.Points(signalGeometry, signalMaterial));
        disposables.push(signalGeometry, signalMaterial);

        network = { nodes, edges, adjacency, signals, signalGeometry, lineMaterial, nodeMaterial, burst: 0 };
        if (reduceMotion) render();
      },
      undefined,
      () => {
        // The About page remains usable if the decorative model cannot load.
      },
    );

    const pointer = { x: 0, y: 0, targetX: 0, targetY: 0 };
    const onPointerMove = (event) => {
      pointer.targetX = (event.clientX / window.innerWidth - 0.5) * 2;
      pointer.targetY = (event.clientY / window.innerHeight - 0.5) * 2;
    };
    window.addEventListener("pointermove", onPointerMove);

    let scrollProgress = 0;
    const onScroll = () => { scrollProgress = Math.min(window.scrollY / 900, 1.5); };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();

    const onPointerDown = (event) => {
      if (event.target.closest("button, a, input, textarea, select, label") || window.scrollY > 720) return;
      if (!network) return;
      network.burst = 1;
      network.signals.forEach((signal, index) => {
        signal.progress = index / network.signals.length;
        signal.speed = 1.4 + Math.random() * 1.2;
      });
    };
    window.addEventListener("pointerdown", onPointerDown);

    const layout = () => {
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      const visibleHeight = 2 * Math.tan((camera.fov * Math.PI) / 360) * camera.position.z;
      const wide = camera.aspect > 1.1;
      brainGroup.position.set(wide ? visibleHeight * camera.aspect * 0.2 : 0, wide ? visibleHeight * 0.03 : 0, 0);
      brainGroup.userData.scale = wide ? 1 : 0.78;
    };
    layout();

    const resize = () => {
      width = mount.clientWidth || window.innerWidth;
      height = mount.clientHeight || window.innerHeight;
      renderer.setSize(width, height);
      composer.setSize(width, height);
      layout();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(mount);

    const clock = new THREE.Clock();
    const from = new THREE.Vector3();
    const to = new THREE.Vector3();
    let frame = 0;
    let running = true;
    const render = () => {
      const delta = Math.min(clock.getDelta(), 0.05);
      const time = clock.elapsedTime;
      pointer.x += (pointer.targetX - pointer.x) * 0.045;
      pointer.y += (pointer.targetY - pointer.y) * 0.045;
      brainGroup.rotation.x = 0.08 + pointer.y * 0.12;
      brainGroup.rotation.y = -0.34 + time * 0.075 + scrollProgress * 0.7 - pointer.x * 0.07;
      brainGroup.rotation.z = 0.03 - pointer.x * 0.045;
      brainGroup.scale.setScalar((brainGroup.userData.scale || 1) * (1 + Math.sin(time * 0.7) * 0.012));
      camera.position.set(pointer.x * 0.75, -pointer.y * 0.5, 15 + scrollProgress * 2.4);
      camera.lookAt(brainGroup.position.x * 0.55, brainGroup.position.y, 0);

      if (network) {
        network.burst = Math.max(0, network.burst - delta * 0.76);
        network.lineMaterial.opacity = 0.42 + network.burst * 0.34;
        network.nodeMaterial.size = 0.25 + Math.sin(time * 2.3) * 0.018 + network.burst * 0.08;
        bloom.strength = 0.85 + network.burst * 0.55;
        const positions = network.signalGeometry.attributes.position;
        network.signals.forEach((signal, index) => {
          signal.progress += signal.speed * delta;
          if (signal.progress >= 1) {
            signal.progress = 0;
            signal.edge = Math.floor(Math.random() * network.edges.length);
            signal.speed = 0.42 + Math.random() * 0.8;
          }
          const [a, b] = network.edges[signal.edge];
          from.copy(network.nodes[a]).lerp(network.nodes[b], signal.progress);
          positions.setXYZ(index, from.x, from.y, from.z);
        });
        positions.needsUpdate = true;
      }
      neuralCores.forEach((core, index) => {
        const wave = 0.5 + 0.5 * Math.sin(time * 1.15 + core.userData.phase);
        core.material.opacity = 0.055 + wave * 0.12 + (network?.burst || 0) * 0.14;
        const base = coreSpecs[index].scale;
        core.scale.setScalar(base * (0.92 + wave * 0.16));
      });
      composer.render();
    };

    const animate = () => {
      if (!running) return;
      frame = requestAnimationFrame(animate);
      render();
    };
    if (reduceMotion) render(); else animate();

    const onVisibility = () => {
      if (document.hidden) {
        running = false;
        cancelAnimationFrame(frame);
      } else if (!reduceMotion && !running) {
        running = true;
        clock.getDelta();
        animate();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      disposed = true;
      running = false;
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("scroll", onScroll);
      document.removeEventListener("visibilitychange", onVisibility);
      disposables.forEach((item) => item.dispose?.());
      composer.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode === mount) mount.removeChild(renderer.domElement);
    };
  }, []);

  return <div ref={mountRef} className="three-bg" aria-hidden="true" />;
}
