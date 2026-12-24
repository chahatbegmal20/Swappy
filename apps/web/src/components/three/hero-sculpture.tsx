"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";

/**
 * Vanilla Three.js hero form.
 * Uses Timer instead of the deprecated Clock, and stays transparent until the first frame.
 */
export function HeroSculpture({
  className,
  reduceMotion = false,
  onReady,
}: {
  className?: string;
  reduceMotion?: boolean;
  onReady?: () => void;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const onReadyRef = useRef(onReady);

  useEffect(() => {
    onReadyRef.current = onReady;
  }, [onReady]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    const renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: "high-performance",
      stencil: false,
    });
    renderer.setClearColor(0x000000, 0);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.background = "transparent";
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
    camera.position.set(0, 0, 5.4);

    scene.add(new THREE.AmbientLight(0xf4f1ec, 0.7));
    scene.add(new THREE.HemisphereLight(0xf4f1ec, 0x1a1c20, 0.85));
    const key = new THREE.DirectionalLight(0xf4f1ec, 1.55);
    key.position.set(3.4, 4.2, 2.6);
    scene.add(key);
    const fill = new THREE.DirectionalLight(0x5b8fa8, 0.7);
    fill.position.set(-3.2, -0.6, -2.4);
    scene.add(fill);

    const group = new THREE.Group();
    group.position.set(0.72, 0.02, 0);
    scene.add(group);

    const coreGeometry = new THREE.IcosahedronGeometry(0.82, 1);
    const coreMaterial = new THREE.MeshStandardMaterial({
      color: 0xc4b8a5,
      metalness: 0.28,
      roughness: 0.34,
    });
    const core = new THREE.Mesh(coreGeometry, coreMaterial);
    group.add(core);

    const wireGeometry = new THREE.IcosahedronGeometry(0.98, 0);
    const wireMaterial = new THREE.MeshBasicMaterial({
      color: 0xe0d6c8,
      wireframe: true,
      transparent: true,
      opacity: 0.22,
    });
    const wire = new THREE.Mesh(wireGeometry, wireMaterial);
    group.add(wire);

    const timer = new THREE.Timer();
    timer.connect(document);

    const pointer = { x: 0, y: 0 };
    const onMove = (event: PointerEvent) => {
      pointer.x = (event.clientX / window.innerWidth) * 2 - 1;
      pointer.y = (event.clientY / window.innerHeight) * 2 - 1;
    };
    window.addEventListener("pointermove", onMove, { passive: true });

    const resize = () => {
      const width = host.clientWidth;
      const height = host.clientHeight;
      if (width < 2 || height < 2) return;
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(host);

    let frame = 0;
    let announced = false;

    const tick = (timestamp?: number) => {
      frame = window.requestAnimationFrame(tick);
      timer.update(timestamp);
      const t = timer.getElapsed();

      if (reduceMotion) {
        group.rotation.y = 0.35;
        group.position.y = 0.05;
      } else {
        group.rotation.y = t * 0.18 + pointer.x * 0.18;
        group.rotation.x = Math.sin(t * 0.32) * 0.12 + pointer.y * 0.08;
        group.position.y = 0.05 + Math.sin(t * 0.9) * 0.06;
        wire.rotation.y = -t * 0.08;
      }

      renderer.render(scene, camera);

      if (!announced && host.clientWidth > 1 && host.clientHeight > 1) {
        announced = true;
        onReadyRef.current?.();
      }
    };
    tick();

    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onMove);
      observer.disconnect();
      timer.disconnect();
      coreGeometry.dispose();
      coreMaterial.dispose();
      wireGeometry.dispose();
      wireMaterial.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [reduceMotion]);

  return <div ref={hostRef} className={className} aria-hidden />;
}
