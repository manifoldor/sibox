/* Sibox Offline 3D Viewer (.glb / .ply / .obj) — Zero External CDNs, Material Light Canvas */
(function () {
  "use strict";

  const MAX_POINTS = 35000;
  const MAX_FACES = 24000;

  function computeBounds(positions) {
    let minX = Infinity, minY = Infinity, minZ = Infinity;
    let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
    for (let i = 0; i < positions.length; i += 3) {
      const x = positions[i], y = positions[i + 1], z = positions[i + 2];
      if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) continue;
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (y < minY) minY = y; if (y > maxY) maxY = y;
      if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
    }
    if (!Number.isFinite(minX)) {
      return { cx: 0, cy: 0, cz: 0, scale: 1 };
    }
    const cx = (minX + maxX) * 0.5;
    const cy = (minY + maxY) * 0.5;
    const cz = (minZ + maxZ) * 0.5;
    const extent = Math.max(maxX - minX, maxY - minY, maxZ - minZ, 1e-5);
    return { cx, cy, cz, scale: 1.7 / extent };
  }

  function normalizePositions(rawPositions) {
    const { cx, cy, cz, scale } = computeBounds(rawPositions);
    const out = new Float32Array(rawPositions.length);
    for (let i = 0; i < rawPositions.length; i += 3) {
      out[i] = (rawPositions[i] - cx) * scale;
      out[i + 1] = (rawPositions[i + 1] - cy) * scale;
      out[i + 2] = (rawPositions[i + 2] - cz) * scale;
    }
    return out;
  }

  function parseOBJ(text) {
    const verts = [];
    const faces = [];
    const lines = text.split(/\r?\n/);
    for (const raw of lines) {
      const line = raw.trim();
      if (!line || line.startsWith("#")) continue;
      if (line.startsWith("v ")) {
        const parts = line.split(/\s+/);
        if (parts.length >= 4) {
          verts.push(parseFloat(parts[1]), parseFloat(parts[2]), parseFloat(parts[3]));
        }
      } else if (line.startsWith("f ")) {
        const parts = line.split(/\s+/).slice(1);
        const idx = [];
        for (const p of parts) {
          let vi = parseInt(p.split("/")[0], 10);
          if (!Number.isFinite(vi)) continue;
          if (vi < 0) vi = verts.length / 3 + vi;
          else vi = vi - 1;
          idx.push(vi);
        }
        for (let k = 1; k + 1 < idx.length && faces.length / 3 < MAX_FACES; k++) {
          faces.push(idx[0], idx[k], idx[k + 1]);
        }
      }
    }
    return {
      positions: normalizePositions(new Float32Array(verts)),
      colors: null,
      faces: new Uint32Array(faces),
      totalVertices: verts.length / 3,
      totalFaces: faces.length / 3,
    };
  }

  function plyTypeSize(t) {
    switch (t) {
      case "char": case "int8": case "uchar": case "uint8": return 1;
      case "short": case "int16": case "ushort": case "uint16": return 2;
      case "int": case "int32": case "uint": case "uint32": case "float": case "float32": return 4;
      case "double": case "float64": return 8;
      default: return 4;
    }
  }

  function readPlyScalar(dv, off, t, le) {
    switch (t) {
      case "char": case "int8": return dv.getInt8(off);
      case "uchar": case "uint8": return dv.getUint8(off);
      case "short": case "int16": return dv.getInt16(off, le);
      case "ushort": case "uint16": return dv.getUint16(off, le);
      case "int": case "int32": return dv.getInt32(off, le);
      case "uint": case "uint32": return dv.getUint32(off, le);
      case "double": case "float64": return dv.getFloat64(off, le);
      case "float": case "float32": default: return dv.getFloat32(off, le);
    }
  }

  function parsePLY(buf) {
    const bytes = new Uint8Array(buf);
    const headDecoder = new TextDecoder("ascii");
    const probeLen = Math.min(bytes.length, 32768);
    const headText = headDecoder.decode(bytes.subarray(0, probeLen));
    const endMarker = headText.indexOf("end_header");
    if (endMarker === -1) throw new Error("Invalid PLY header");

    let headerEndByte = endMarker + "end_header".length;
    if (bytes[headerEndByte] === 13 && bytes[headerEndByte + 1] === 10) headerEndByte += 2;
    else if (bytes[headerEndByte] === 10 || bytes[headerEndByte] === 13) headerEndByte += 1;

    const lines = headText.slice(0, endMarker).split(/\r?\n/);
    let format = "ascii";
    const elements = [];
    let currentEl = null;

    for (const raw of lines) {
      const line = raw.trim();
      if (!line || line.startsWith("comment") || line.startsWith("obj_info")) continue;
      const parts = line.split(/\s+/);
      if (parts[0] === "format") {
        format = parts[1];
      } else if (parts[0] === "element") {
        currentEl = { name: parts[1], count: parseInt(parts[2], 10) || 0, props: [], stride: 0 };
        elements.push(currentEl);
      } else if (parts[0] === "property" && currentEl) {
        if (parts[1] === "list") {
          currentEl.props.push({ isList: true, countType: parts[2], itemType: parts[3], name: parts[4] });
        } else {
          const size = plyTypeSize(parts[1]);
          currentEl.props.push({ isList: false, type: parts[1], name: parts[2], offset: currentEl.stride, size });
          currentEl.stride += size;
        }
      }
    }

    const vEl = elements.find((e) => e.name === "vertex");
    const fEl = elements.find((e) => e.name === "face");
    if (!vEl) throw new Error("PLY missing vertex element");

    const vCount = vEl.count;
    const step = Math.max(1, Math.ceil(vCount / MAX_POINTS));
    const keptCount = Math.ceil(vCount / step);
    const positions = new Float32Array(keptCount * 3);
    const colors = [];
    let hasColor = false;

    const propByName = (name) => vEl.props.find((p) => !p.isList && p.name === name);
    const px = propByName("x"), py = propByName("y"), pz = propByName("z");
    const pr = propByName("red"), pg = propByName("green"), pb = propByName("blue");
    const f0 = propByName("f_dc_0"), f1 = propByName("f_dc_1"), f2 = propByName("f_dc_2");
    if (!px || !py || !pz) throw new Error("PLY missing x/y/z coordinates");

    const faces = [];

    if (format === "ascii") {
      const body = new TextDecoder("utf-8").decode(bytes.subarray(headerEndByte)).trim().split(/\r?\n/);
      const ix = vEl.props.indexOf(px), iy = vEl.props.indexOf(py), iz = vEl.props.indexOf(pz);
      const ir = pr ? vEl.props.indexOf(pr) : -1;
      const ig = pg ? vEl.props.indexOf(pg) : -1;
      const ib = pb ? vEl.props.indexOf(pb) : -1;
      const if0 = f0 ? vEl.props.indexOf(f0) : -1;
      const if1 = f1 ? vEl.props.indexOf(f1) : -1;
      const if2 = f2 ? vEl.props.indexOf(f2) : -1;

      let outIdx = 0;
      for (let i = 0; i < vCount && i < body.length; i += step) {
        const cols = body[i].trim().split(/\s+/);
        positions[outIdx * 3] = parseFloat(cols[ix]) || 0;
        positions[outIdx * 3 + 1] = parseFloat(cols[iy]) || 0;
        positions[outIdx * 3 + 2] = parseFloat(cols[iz]) || 0;
        if (ir >= 0 && ig >= 0 && ib >= 0) {
          hasColor = true;
          colors.push(parseInt(cols[ir], 10) || 0, parseInt(cols[ig], 10) || 0, parseInt(cols[ib], 10) || 0);
        } else if (if0 >= 0 && if1 >= 0 && if2 >= 0) {
          hasColor = true;
          const SH_C0 = 0.28209479177387814;
          const cR = Math.max(0, Math.min(255, Math.round((0.5 + SH_C0 * (parseFloat(cols[if0]) || 0)) * 255)));
          const cG = Math.max(0, Math.min(255, Math.round((0.5 + SH_C0 * (parseFloat(cols[if1]) || 0)) * 255)));
          const cB = Math.max(0, Math.min(255, Math.round((0.5 + SH_C0 * (parseFloat(cols[if2]) || 0)) * 255)));
          colors.push(cR, cG, cB);
        }
        outIdx++;
      }

      if (fEl && step === 1) {
        const faceStart = vCount;
        for (let fi = 0; fi < fEl.count && faceStart + fi < body.length && faces.length / 3 < MAX_FACES; fi++) {
          const cols = body[faceStart + fi].trim().split(/\s+/);
          const n = parseInt(cols[0], 10) || 0;
          if (n >= 3) {
            const a = parseInt(cols[1], 10);
            for (let k = 2; k < n; k++) {
              faces.push(a, parseInt(cols[k], 10), parseInt(cols[k + 1] || cols[n], 10));
            }
          }
        }
      }
    } else if (format === "binary_little_endian" || format === "binary_big_endian") {
      const le = format === "binary_little_endian";
      const dv = new DataView(buf);
      let outIdx = 0;
      for (let i = 0; i < vCount; i += step) {
        const base = headerEndByte + i * vEl.stride;
        if (base + vEl.stride > buf.byteLength) break;
        positions[outIdx * 3] = readPlyScalar(dv, base + px.offset, px.type, le);
        positions[outIdx * 3 + 1] = readPlyScalar(dv, base + py.offset, py.type, le);
        positions[outIdx * 3 + 2] = readPlyScalar(dv, base + pz.offset, pz.type, le);
        if (pr && pg && pb) {
          hasColor = true;
          colors.push(
            readPlyScalar(dv, base + pr.offset, pr.type, le),
            readPlyScalar(dv, base + pg.offset, pg.type, le),
            readPlyScalar(dv, base + pb.offset, pb.type, le)
          );
        } else if (f0 && f1 && f2) {
          hasColor = true;
          const SH_C0 = 0.28209479177387814;
          const cR = Math.max(0, Math.min(255, Math.round((0.5 + SH_C0 * readPlyScalar(dv, base + f0.offset, f0.type, le)) * 255)));
          const cG = Math.max(0, Math.min(255, Math.round((0.5 + SH_C0 * readPlyScalar(dv, base + f1.offset, f1.type, le)) * 255)));
          const cB = Math.max(0, Math.min(255, Math.round((0.5 + SH_C0 * readPlyScalar(dv, base + f2.offset, f2.type, le)) * 255)));
          colors.push(cR, cG, cB);
        }
        outIdx++;
      }

      if (fEl && step === 1) {
        let cursor = headerEndByte + vCount * vEl.stride;
        const listProp = fEl.props.find((p) => p.isList);
        if (listProp) {
          const cSize = plyTypeSize(listProp.countType);
          const iSize = plyTypeSize(listProp.itemType);
          for (let fi = 0; fi < fEl.count && cursor + cSize <= buf.byteLength && faces.length / 3 < MAX_FACES; fi++) {
            const cnt = readPlyScalar(dv, cursor, listProp.countType, le);
            cursor += cSize;
            if (cursor + cnt * iSize > buf.byteLength) break;
            if (cnt >= 3) {
              const a = readPlyScalar(dv, cursor, listProp.itemType, le);
              for (let k = 1; k + 1 < cnt; k++) {
                faces.push(
                  a,
                  readPlyScalar(dv, cursor + k * iSize, listProp.itemType, le),
                  readPlyScalar(dv, cursor + (k + 1) * iSize, listProp.itemType, le)
                );
              }
            }
            cursor += cnt * iSize;
          }
        }
      }
    } else {
      throw new Error(`Unsupported PLY format: ${format}`);
    }

    return {
      positions: normalizePositions(positions),
      colors: hasColor ? new Uint8Array(colors) : null,
      faces: new Uint32Array(faces),
      totalVertices: vCount,
      totalFaces: fEl ? fEl.count : 0,
    };
  }

  function parseGLB(buf) {
    const dv = new DataView(buf);
    if (buf.byteLength < 20 || dv.getUint32(0, true) !== 0x46546c67) {
      throw new Error("Invalid GLB binary header");
    }
    let offset = 12;
    let gltfJson = null;
    let binChunk = null;
    while (offset + 8 <= buf.byteLength) {
      const chunkLen = dv.getUint32(offset, true);
      const chunkType = dv.getUint32(offset + 4, true);
      offset += 8;
      if (chunkType === 0x4e4f534a) {
        gltfJson = JSON.parse(new TextDecoder("utf-8").decode(new Uint8Array(buf, offset, chunkLen)));
      } else if (chunkType === 0x004e4942) {
        binChunk = new DataView(buf, offset, chunkLen);
      }
      offset += chunkLen;
    }
    if (!gltfJson || !binChunk) throw new Error("GLB missing JSON or BIN chunk");

    const accessors = gltfJson.accessors || [];
    const bufferViews = gltfJson.bufferViews || [];
    const verts = [];
    const faces = [];

    for (const mesh of gltfJson.meshes || []) {
      for (const prim of mesh.primitives || []) {
        const posAccIdx = prim.attributes?.POSITION;
        if (posAccIdx == null) continue;
        const acc = accessors[posAccIdx];
        const bv = bufferViews[acc.bufferView];
        if (!bv || acc.componentType !== 5126) continue;
        const stride = bv.byteStride || 12;
        const startByte = (bv.byteOffset || 0) + (acc.byteOffset || 0);
        const vertBase = verts.length / 3;

        for (let i = 0; i < acc.count; i++) {
          const p = startByte + i * stride;
          if (p + 12 > binChunk.byteLength) break;
          verts.push(
            binChunk.getFloat32(p, true),
            binChunk.getFloat32(p + 4, true),
            binChunk.getFloat32(p + 8, true)
          );
        }

        if (prim.indices != null) {
          const iAcc = accessors[prim.indices];
          const iBv = bufferViews[iAcc.bufferView];
          if (iBv) {
            const iStart = (iBv.byteOffset || 0) + (iAcc.byteOffset || 0);
            const cType = iAcc.componentType;
            const elemBytes = cType === 5125 ? 4 : (cType === 5123 ? 2 : 1);
            const iStride = iBv.byteStride || elemBytes;
            const readIdx = (k) => {
              const p = iStart + k * iStride;
              if (cType === 5125) return binChunk.getUint32(p, true);
              if (cType === 5123) return binChunk.getUint16(p, true);
              return binChunk.getUint8(p);
            };
            for (let k = 0; k + 2 < iAcc.count && faces.length / 3 < MAX_FACES; k += 3) {
              faces.push(vertBase + readIdx(k), vertBase + readIdx(k + 1), vertBase + readIdx(k + 2));
            }
          }
        }
      }
    }

    if (verts.length === 0) throw new Error("GLB contains no readable mesh vertices");
    return {
      positions: normalizePositions(new Float32Array(verts)),
      colors: null,
      faces: new Uint32Array(faces),
      totalVertices: verts.length / 3,
      totalFaces: faces.length / 3,
    };
  }

  function renderToContainer(containerEl, model, filename) {
    if (typeof containerEl._sibox3dCleanup === "function") {
      containerEl._sibox3dCleanup();
    }

    const hasFaces = model.faces && model.faces.length >= 3;
    let mode = hasFaces ? "shaded" : "points";
    let autoRotate = true;
    let yaw = 0.62;
    let pitch = 0.34;
    let zoom = 2.6;

    const _t = (k, fb) => (window.SiboxI18n ? window.SiboxI18n.t(k, fb) : fb);
    containerEl.innerHTML = `
      <div style="position:relative;border-radius:10px;overflow:hidden;border:1px solid #E1E6EE;background:#F4F7FC">
        <canvas style="display:block;width:100%;height:220px;cursor:grab"></canvas>
        <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px;padding:8px 10px;background:#FFFFFF;border-top:1px solid #E1E6EE;font-size:11px;color:#444746">
          <span class="mono">${model.totalVertices.toLocaleString()} pts${hasFaces ? ` · ${model.totalFaces.toLocaleString()} tris` : ""}</span>
          <div style="display:flex;gap:4px">
            ${hasFaces ? `<button type="button" data-3d-mode="shaded" class="pill-btn pill-xs pill-tonal">${_t("v3d.solid", "实体")}</button>` : ""}
            ${hasFaces ? `<button type="button" data-3d-mode="wire" class="pill-btn pill-xs pill-white">${_t("v3d.wire", "线框")}</button>` : ""}
            <button type="button" data-3d-mode="points" class="pill-btn pill-xs ${!hasFaces ? "pill-tonal" : "pill-white"}">${_t("v3d.points", "点云")}</button>
            <button type="button" data-3d-rot class="pill-btn pill-xs pill-tonal">${_t("v3d.spin", "旋转")}</button>
            <button type="button" data-3d-reset class="pill-btn pill-xs pill-white">${_t("v3d.reset", "重置")}</button>
          </div>
        </div>
      </div>
    `;

    const canvas = containerEl.querySelector("canvas");
    const ctx = canvas.getContext("2d");
    let rafId = null;
    let dragging = false;
    let lastX = 0, lastY = 0;

    function project(x, y, z, w, h, cosY, sinY, cosP, sinP) {
      const rx = x * cosY + z * sinY;
      const rz = -x * sinY + z * cosY;
      const ry = y * cosP - rz * sinP;
      const tz = y * sinP + rz * cosP;
      const dist = zoom + tz;
      const fov = Math.min(w, h) * 0.92;
      const s = dist > 0.12 ? fov / dist : fov / 0.12;
      return [w * 0.5 + rx * s, h * 0.5 - ry * s, tz, rx, ry];
    }

    function drawFrame() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas.getBoundingClientRect();
      const cssW = Math.max(260, rect.width || 320);
      const cssH = 220;
      if (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr)) {
        canvas.width = Math.round(cssW * dpr);
        canvas.height = Math.round(cssH * dpr);
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = "#F4F7FC";
      ctx.fillRect(0, 0, cssW, cssH);

      if (autoRotate && !dragging) yaw += 0.008;

      const cosY = Math.cos(yaw), sinY = Math.sin(yaw);
      const cosP = Math.cos(pitch), sinP = Math.sin(pitch);

      // Subtle M3 floor grid
      ctx.strokeStyle = "#DCE5F2";
      ctx.lineWidth = 1;
      for (let g = -2; g <= 2; g++) {
        const [x1, y1] = project(g * 0.5, -1.0, -1.0, cssW, cssH, cosY, sinY, cosP, sinP);
        const [x2, y2] = project(g * 0.5, -1.0, 1.0, cssW, cssH, cosY, sinY, cosP, sinP);
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
        const [x3, y3] = project(-1.0, -1.0, g * 0.5, cssW, cssH, cosY, sinY, cosP, sinP);
        const [x4, y4] = project(1.0, -1.0, g * 0.5, cssW, cssH, cosY, sinY, cosP, sinP);
        ctx.beginPath(); ctx.moveTo(x3, y3); ctx.lineTo(x4, y4); ctx.stroke();
      }

      const pos = model.positions;
      const nVerts = pos.length / 3;
      const projX = new Float32Array(nVerts);
      const projY = new Float32Array(nVerts);
      const projZ = new Float32Array(nVerts);
      const camX = new Float32Array(nVerts);
      const camY = new Float32Array(nVerts);

      for (let i = 0; i < nVerts; i++) {
        const [sx, sy, tz, rx, ry] = project(pos[i * 3], pos[i * 3 + 1], pos[i * 3 + 2], cssW, cssH, cosY, sinY, cosP, sinP);
        projX[i] = sx;
        projY[i] = sy;
        projZ[i] = tz;
        camX[i] = rx;
        camY[i] = ry;
      }

      if (mode === "points" || !hasFaces) {
        const col = model.colors;
        for (let i = 0; i < nVerts; i++) {
          if (projZ[i] < -zoom + 0.15) continue;
          if (col) {
            ctx.fillStyle = `rgb(${col[i * 3]},${col[i * 3 + 1]},${col[i * 3 + 2]})`;
          } else {
            const shade = Math.max(0.25, Math.min(0.95, 0.65 - projZ[i] * 0.2));
            ctx.fillStyle = `rgba(26,115,232,${shade.toFixed(2)})`;
          }
          ctx.fillRect(projX[i] - 1, projY[i] - 1, 2.2, 2.2);
        }
      } else {
        const faces = model.faces;
        const triList = [];
        for (let t = 0; t + 2 < faces.length; t += 3) {
          const a = faces[t], b = faces[t + 1], c = faces[t + 2];
          if (a >= nVerts || b >= nVerts || c >= nVerts) continue;
          const depth = (projZ[a] + projZ[b] + projZ[c]) / 3;
          triList.push({ a, b, c, depth });
        }
        triList.sort((u, v) => v.depth - u.depth);

        for (const tri of triList) {
          const { a, b, c } = tri;
          if (mode === "shaded") {
            const ux = camX[b] - camX[a], uy = camY[b] - camY[a], uz = projZ[b] - projZ[a];
            const vx = camX[c] - camX[a], vy = camY[c] - camY[a], vz = projZ[c] - projZ[a];
            let nx = uy * vz - uz * vy;
            let ny = uz * vx - ux * vz;
            let nz = ux * vy - uy * vx;
            const nLen = Math.hypot(nx, ny, nz) || 1;
            nx /= nLen; ny /= nLen; nz /= nLen;
            const light = Math.max(0.28, Math.min(1.0, Math.abs(nx * 0.35 + ny * 0.55 - nz * 0.75) * 0.85 + 0.25));
            const r = Math.round(211 * light + 26 * (1 - light));
            const g = Math.round(227 * light + 115 * (1 - light));
            const bl = Math.round(253 * light + 232 * (1 - light));
            ctx.fillStyle = `rgb(${r},${g},${bl})`;
            ctx.strokeStyle = "rgba(26,115,232,0.18)";
          } else {
            ctx.fillStyle = "rgba(232,240,254,0.35)";
            ctx.strokeStyle = "#0B57D0";
          }
          ctx.lineWidth = mode === "wire" ? 0.9 : 0.45;
          ctx.beginPath();
          ctx.moveTo(projX[a], projY[a]);
          ctx.lineTo(projX[b], projY[b]);
          ctx.lineTo(projX[c], projY[c]);
          ctx.closePath();
          ctx.fill();
          ctx.stroke();
        }
      }

      rafId = requestAnimationFrame(drawFrame);
    }

    canvas.addEventListener("pointerdown", (e) => {
      dragging = true;
      lastX = e.clientX;
      lastY = e.clientY;
      canvas.style.cursor = "grabbing";
      canvas.setPointerCapture?.(e.pointerId);
    });
    canvas.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      yaw += (e.clientX - lastX) * 0.012;
      pitch = Math.max(-1.4, Math.min(1.4, pitch + (e.clientY - lastY) * 0.012));
      lastX = e.clientX;
      lastY = e.clientY;
    });
    const endDrag = () => { dragging = false; canvas.style.cursor = "grab"; };
    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);
    canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      zoom = Math.max(1.2, Math.min(7.5, zoom + e.deltaY * 0.003));
    }, { passive: false });

    containerEl.querySelectorAll("[data-3d-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        mode = btn.dataset["3dMode"];
        containerEl.querySelectorAll("[data-3d-mode]").forEach((b) => {
          b.className = `pill-btn pill-xs ${b === btn ? "pill-tonal" : "pill-white"}`;
        });
      });
    });
    const rotBtn = containerEl.querySelector("[data-3d-rot]");
    rotBtn?.addEventListener("click", () => {
      autoRotate = !autoRotate;
      rotBtn.className = `pill-btn pill-xs ${autoRotate ? "pill-tonal" : "pill-white"}`;
    });
    containerEl.querySelector("[data-3d-reset]")?.addEventListener("click", () => {
      yaw = 0.62;
      pitch = 0.34;
      zoom = 2.6;
    });

    rafId = requestAnimationFrame(drawFrame);
    containerEl._sibox3dCleanup = () => {
      if (rafId != null) cancelAnimationFrame(rafId);
      rafId = null;
    };
  }

  async function mount(containerEl, url, filename) {
    if (!containerEl) return;
    const _t = (k, fb) => (window.SiboxI18n ? window.SiboxI18n.t(k, fb) : fb);
    const ext = (filename || url || "").split(".").pop().toLowerCase();
    containerEl.innerHTML = `<div style="padding:24px;text-align:center;font-size:12px;color:#5F6368">${_t("v3d.loading", "加载 3D 模型…")} (${ext.toUpperCase()})</div>`;
    try {
      const resp = await fetch(url, { credentials: "same-origin" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      let model;
      if (ext === "glb") {
        model = parseGLB(await resp.arrayBuffer());
      } else if (ext === "ply") {
        model = parsePLY(await resp.arrayBuffer());
      } else if (ext === "obj") {
        model = parseOBJ(await resp.text());
      } else {
        throw new Error(`${_t("v3d.unsupported", "暂不支持直接预览该格式")} (.${ext})`);
      }
      renderToContainer(containerEl, model, filename);
    } catch (err) {
      containerEl.innerHTML = `
        <div style="padding:18px;text-align:center;font-size:12px;color:#5F6368;background:#F4F7FC;border-radius:8px">
          ${_t("v3d.errPrefix", "3D 预览异常：")}${err.message || err}
        </div>
      `;
    }
  }

  window.SiboxViewer3D = { mount };
})();
