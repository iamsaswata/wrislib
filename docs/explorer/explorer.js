window.WrisExplorer = (function () {
  const THEME_KEY = "wris_explorer_theme";
  const INDIA_CENTER = [82.5, 22.2];
  const INDIA_ZOOM = 3.8;
  const INDIA_BOUNDS = [
    [68.0, 6.6],
    [97.5, 37.3],
  ];
  const INDIA_FIT_PADDING = { top: 68, bottom: 24, left: 60, right: 24 };
  const CLUSTER_THRESHOLD = 500;
  const EMPTY_FC = { type: "FeatureCollection", features: [] };

  function escapeHtml(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatNum(n) {
    return Number(n || 0).toLocaleString("en-US");
  }

  function haversineKm(lat1, lon1, lat2, lon2) {
    const r = 6371.0;
    const toRad = Math.PI / 180;
    const dLat = (lat2 - lat1) * toRad;
    const dLon = (lon2 - lon1) * toRad;
    const a =
      Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(lat1 * toRad) *
        Math.cos(lat2 * toRad) *
        Math.sin(dLon / 2) *
        Math.sin(dLon / 2);
    return 2 * r * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  function pointInPolygon(x, y, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const xi = ring[i][0];
      const yi = ring[i][1];
      const xj = ring[j][0];
      const yj = ring[j][1];
      const intersect =
        yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi + 1e-12) + xi;
      if (intersect) inside = !inside;
    }
    return inside;
  }

  function makeGeodesicCircle(lat, lon, radiusKm, steps) {
    const count = steps || 72;
    const coords = [];
    const latRad = (lat * Math.PI) / 180;
    const lonRad = (lon * Math.PI) / 180;
    const ang = radiusKm / 6371.0;
    const sinLat = Math.sin(latRad);
    const cosLat = Math.cos(latRad);
    const sinAng = Math.sin(ang);
    const cosAng = Math.cos(ang);
    for (let i = 0; i <= count; i++) {
      const brng = (i * 2 * Math.PI) / count;
      const pLat = Math.asin(sinLat * cosAng + cosLat * sinAng * Math.cos(brng));
      const pLon =
        lonRad + Math.atan2(Math.sin(brng) * sinAng * cosLat, cosAng - sinLat * Math.sin(pLat));
      coords.push([(pLon * 180) / Math.PI, (pLat * 180) / Math.PI]);
    }
    return {
      type: "Feature",
      properties: {},
      geometry: { type: "Polygon", coordinates: [coords] },
    };
  }

  function geojsonBounds(features) {
    let minLon = Infinity;
    let minLat = Infinity;
    let maxLon = -Infinity;
    let maxLat = -Infinity;
    function scan(arr) {
      if (!Array.isArray(arr) || arr.length === 0) return;
      if (typeof arr[0] === "number") {
        if (arr[0] < minLon) minLon = arr[0];
        if (arr[0] > maxLon) maxLon = arr[0];
        if (arr[1] < minLat) minLat = arr[1];
        if (arr[1] > maxLat) maxLat = arr[1];
      } else {
        for (let i = 0; i < arr.length; i++) scan(arr[i]);
      }
    }
    for (let i = 0; i < features.length; i++) {
      const g = features[i].geometry;
      if (g && g.coordinates) scan(g.coordinates);
    }
    if (!Number.isFinite(minLon)) return null;
    return [
      [minLon, minLat],
      [maxLon, maxLat],
    ];
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (_) {}
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (_) {}
    document.body.removeChild(ta);
    return ok;
  }

  function triggerDownload(filename, content, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function csvCell(val) {
    if (val === null || val === undefined) return "";
    const s = String(val);
    if (/[",\n\r]/.test(s)) return '"' + s.replace(/"/g, '""') + '"';
    return s;
  }

  let toastTimer = null;
  function showToast(message, durationMs) {
    let el = document.getElementById("wris-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "wris-toast";
      el.className = "toast";
      document.body.appendChild(el);
    }
    el.textContent = message;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), durationMs || 2200);
  }

  function detectParentTheme() {
    try {
      if (
        window.parent &&
        window.parent !== window &&
        window.parent.document &&
        window.parent.document.body
      ) {
        const scheme = window.parent.document.body.getAttribute("data-md-color-scheme");
        if (scheme === "slate") return "dark";
        if (scheme) return "light";
      }
    } catch (_) {}
    return null;
  }

  function getInitialTheme() {
    const parentTheme = detectParentTheme();
    if (parentTheme) return parentTheme;
    try {
      const saved = localStorage.getItem(THEME_KEY);
      if (saved === "dark" || saved === "light") return saved;
    } catch (_) {}
    if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      return "dark";
    }
    return "light";
  }

  function getTheme() {
    const attr = document.documentElement.getAttribute("data-theme");
    if (attr === "dark" || attr === "light") return attr;
    return getInitialTheme();
  }

  function applyTheme(theme, persist) {
    document.documentElement.setAttribute("data-theme", theme);
    if (persist) {
      try {
        localStorage.setItem(THEME_KEY, theme);
      } catch (_) {}
    }
  }

  async function fetchDatasetPayload(ds) {
    const res = await fetch(ds.data_file);
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    return await res.json();
  }

  function buildWqDatasetStore(raw) {
    const c = raw.cols;
    const d = raw.dict;
    const n = c.code.length;
    const lat = new Float32Array(n);
    const lon = new Float32Array(n);
    const searchText = new Array(n);
    const basinCounts = {};
    const stateCounts = {};
    const paramEntries = Array.isArray(raw.param_index) ? raw.param_index : [];
    const paramIndexByName = new Map();
    for (let p = 0; p < paramEntries.length; p++) {
      const entry = paramEntries[p];
      if (entry && entry.id) {
        paramIndexByName.set(entry.id, p);
      }
    }
    const paramSets = new Array(n);

    for (let i = 0; i < n; i++) {
      lat[i] = c.lat[i];
      lon[i] = c.lon[i];
      const st = c.s[i] >= 0 ? d.state[c.s[i]] : "";
      const dist = c.d[i] >= 0 ? d.district[c.d[i]] : "";
      const bas = c.b[i] >= 0 ? d.basin[c.b[i]] : "";
      const sub = c.sb[i] >= 0 ? d.sub_basin[c.sb[i]] : "";
      const ag = c.a[i] >= 0 ? d.agency[c.a[i]] : "";
      const wt = c.wt && d.well_type && c.wt[i] >= 0 ? d.well_type[c.wt[i]] : "";
      const aq = c.aq && d.aquifer && c.aq[i] >= 0 ? d.aquifer[c.aq[i]] : "";
      const pIndices = Array.isArray(c.p[i]) ? c.p[i] : [];
      paramSets[i] = new Set(pIndices);
      if (bas) basinCounts[bas] = (basinCounts[bas] || 0) + 1;
      if (st) stateCounts[st] = (stateCounts[st] || 0) + 1;
      searchText[i] = (
        c.code[i] +
        " " +
        (c.name[i] || "") +
        " " +
        st +
        " " +
        dist +
        " " +
        bas +
        " " +
        sub +
        " " +
        ag +
        " " +
        wt +
        " " +
        aq
      ).toLowerCase();
    }

    const parameterOptions = paramEntries.map((entry) => {
      const id = entry.id;
      const label = entry.label && entry.label !== id ? `${id} — ${entry.label}` : id;
      return {
        value: id,
        label,
        unit: entry.unit || null,
        n_stations: typeof entry.n_stations === "number" ? entry.n_stations : null,
      };
    });

    return {
      columnar: true,
      count: n,
      meta: raw.meta || null,
      param_index: paramEntries,
      dict: d,
      cols: c,
      lat,
      lon,
      searchText,
      basinCounts,
      stateCounts,
      basins: d.basin.slice().sort(),
      states: d.state.slice().sort(),
      agencies: d.agency.slice().sort(),
      parameters: parameterOptions,
      hasParameter(idx, paramName) {
        const pIdx = paramIndexByName.get(paramName);
        if (pIdx === undefined) return false;
        return paramSets[idx].has(pIdx);
      },
      getMeasuredParameters(idx) {
        const pIndices = Array.isArray(c.p[idx]) ? c.p[idx] : [];
        return pIndices
          .map((pIdx) => (paramEntries[pIdx] ? paramEntries[pIdx].id : null))
          .filter(Boolean);
      },
      getRecord(idx) {
        const measured = this.getMeasuredParameters(idx);
        const d0 = c.d0 ? c.d0[idx] : null;
        const d1 = c.d1 ? c.d1[idx] : null;
        const dateRange = d0 && d1 ? (d0 === d1 ? d0 : `${d0} to ${d1}`) : d0 || d1 || null;
        return {
          id: c.code[idx],
          name: c.name[idx] || c.code[idx],
          lat: c.lat[idx],
          lon: c.lon[idx],
          state: c.s[idx] >= 0 ? d.state[c.s[idx]] : null,
          district: c.d[idx] >= 0 ? d.district[c.d[idx]] : null,
          basin: c.b[idx] >= 0 ? d.basin[c.b[idx]] : null,
          sub_basin: c.sb[idx] >= 0 ? d.sub_basin[c.sb[idx]] : null,
          agency: c.a[idx] >= 0 ? d.agency[c.a[idx]] : null,
          ...(c.wt && d.well_type ? { well_type: c.wt[idx] >= 0 ? d.well_type[c.wt[idx]] : null } : {}),
          ...(c.depth ? { well_depth_m: c.depth[idx] } : {}),
          ...(c.aq && d.aquifer ? { aquifer_type: c.aq[idx] >= 0 ? d.aquifer[c.aq[idx]] : null } : {}),
          n_samples: c.n ? c.n[idx] : null,
          date_range: dateRange,
          parameters_count: measured.length,
          parameters: measured,
        };
      },
      getCode(idx) {
        return c.code[idx];
      },
      getBasin(idx) {
        return c.b[idx] >= 0 ? d.basin[c.b[idx]] : null;
      },
      getState(idx) {
        return c.s[idx] >= 0 ? d.state[c.s[idx]] : null;
      },
      getAgency(idx) {
        return c.a[idx] >= 0 ? d.agency[c.a[idx]] : null;
      },
      getCategoryValue() {
        return null;
      },
      getHoverSummary(idx) {
        const name = c.name[idx] || c.code[idx];
        const dist = c.d[idx] >= 0 ? d.district[c.d[idx]] : c.s[idx] >= 0 ? d.state[c.s[idx]] : "";
        const pCount = Array.isArray(c.p[idx]) ? c.p[idx].length : 0;
        return [name, dist, `${pCount} params`].filter(Boolean).join(" · ");
      },
    };
  }

  function renderSwqMeasuredParamsHtml(params, escapeHtmlFn) {
    if (!Array.isArray(params) || params.length === 0) return "";
    const pills = params
      .map((p) => `<span class="id-pill" style="font-size:10px;padding:1px 5px">${escapeHtmlFn(p)}</span>`)
      .join(" ");
    return `
      <div style="margin-top:8px">
        <div class="meta-label" style="margin-bottom:4px">Measured Parameters (${params.length})</div>
        <div style="display:flex;flex-wrap:wrap;gap:4px;max-height:96px;overflow-y:auto">${pills}</div>
      </div>
    `;
  }

  function appendWqParametersArg(args, filters, store, selIdx, datasetId) {
    if (filters && filters.parameter) {
      args.push(`parameters=${JSON.stringify(filters.parameter)}`);
      return;
    }
    const defaults =
      datasetId === "gwq" ? ["ec_gen", "f", "no3"] : ["_do", "bod3_27", "ph_gen"];
    if (
      Array.isArray(selIdx) &&
      selIdx.length === 1 &&
      store &&
      typeof store.getMeasuredParameters === "function"
    ) {
      const measured = store.getMeasuredParameters(selIdx[0]);
      if (Array.isArray(measured) && measured.length > 0) {
        const measuredSet = new Set(measured);
        const overlap = defaults.filter((p) => measuredSet.has(p));
        const chosen = overlap.length > 0 ? overlap : measured.slice(0, 3);
        args.push(`parameters=[${chosen.map((p) => JSON.stringify(p)).join(", ")}]`);
        return;
      }
    }
    args.push(`parameters=[${defaults.map((p) => JSON.stringify(p)).join(", ")}]`);
  }

  function buildDatasetStore(ds, raw) {
    if (
      raw &&
      (raw.format === "dict_columnar_swq_v1" || raw.format === "dict_columnar_gwq_v1")
    ) {
      return buildWqDatasetStore(raw);
    }
    if (raw && raw.format === "dict_columnar_v1" && raw.cols && raw.dict) {
      const c = raw.cols;
      const d = raw.dict;
      const n = c.code.length;
      const lat = new Float32Array(n);
      const lon = new Float32Array(n);
      const searchText = new Array(n);
      const basinCounts = {};
      const stateCounts = {};
      for (let i = 0; i < n; i++) {
        lat[i] = c.lat[i];
        lon[i] = c.lon[i];
        const st = c.s[i] >= 0 ? d.state[c.s[i]] : "";
        const dist = c.d[i] >= 0 ? d.district[c.d[i]] : "";
        const bas = c.b[i] >= 0 ? d.basin[c.b[i]] : "";
        const sub = c.sb[i] >= 0 ? d.sub_basin[c.sb[i]] : "";
        const ag = c.a[i] >= 0 ? d.agency[c.a[i]] : "";
        if (bas) basinCounts[bas] = (basinCounts[bas] || 0) + 1;
        if (st) stateCounts[st] = (stateCounts[st] || 0) + 1;
        searchText[i] = (
          c.code[i] +
          " " +
          (c.name[i] || "") +
          " " +
          st +
          " " +
          dist +
          " " +
          bas +
          " " +
          sub +
          " " +
          ag
        ).toLowerCase();
      }
      return {
        columnar: true,
        count: n,
        dict: d,
        cols: c,
        lat,
        lon,
        searchText,
        basinCounts,
        stateCounts,
        basins: d.basin.slice().sort(),
        states: d.state.slice().sort(),
        agencies: d.agency.slice().sort(),
        getRecord(idx) {
          return {
            id: c.code[idx],
            name: c.name[idx],
            lat: c.lat[idx],
            lon: c.lon[idx],
            well_depth_m: c.depth[idx],
            state: c.s[idx] >= 0 ? d.state[c.s[idx]] : null,
            district: c.d[idx] >= 0 ? d.district[c.d[idx]] : null,
            basin: c.b[idx] >= 0 ? d.basin[c.b[idx]] : null,
            sub_basin: c.sb[idx] >= 0 ? d.sub_basin[c.sb[idx]] : null,
            agency: c.a[idx] >= 0 ? d.agency[c.a[idx]] : null,
            mode: c.m[idx] >= 0 ? d.mode[c.m[idx]] : "Manual",
            well_type: c.wt[idx] >= 0 ? d.well_type[c.wt[idx]] : null,
            aquifer_type: c.aq[idx] >= 0 ? d.aquifer[c.aq[idx]] : null,
          };
        },
        getCode(idx) {
          return c.code[idx];
        },
        getBasin(idx) {
          return c.b[idx] >= 0 ? d.basin[c.b[idx]] : null;
        },
        getState(idx) {
          return c.s[idx] >= 0 ? d.state[c.s[idx]] : null;
        },
        getAgency(idx) {
          return c.a[idx] >= 0 ? d.agency[c.a[idx]] : null;
        },
        getCategoryValue(idx) {
          return c.m[idx] >= 0 ? d.mode[c.m[idx]] : "Manual";
        },
        getHoverSummary(idx) {
          const name = c.name[idx] || c.code[idx];
          const dist = c.d[idx] >= 0 ? d.district[c.d[idx]] : c.s[idx] >= 0 ? d.state[c.s[idx]] : "";
          const mode = c.m[idx] >= 0 ? d.mode[c.m[idx]] : "";
          return [name, dist, mode].filter(Boolean).join(" · ");
        },
      };
    }

    const list = Array.isArray(raw) ? raw : [];
    const n = list.length;
    const lat = new Float32Array(n);
    const lon = new Float32Array(n);
    const searchText = new Array(n);
    const basinCounts = {};
    const stateCounts = {};
    const basinSet = new Set();
    const stateSet = new Set();
    const agencySet = new Set();
    const catField = ds.categoryField;

    for (let i = 0; i < n; i++) {
      const r = list[i];
      lat[i] = r.lat;
      lon[i] = r.lon;
      if (r.basin) {
        basinSet.add(r.basin);
        basinCounts[r.basin] = (basinCounts[r.basin] || 0) + 1;
      }
      if (r.state) {
        stateSet.add(r.state);
        stateCounts[r.state] = (stateCounts[r.state] || 0) + 1;
      }
      if (r.agency) {
        agencySet.add(r.agency);
      }
      searchText[i] = (
        (r.id || "") +
        " " +
        (r.name || "") +
        " " +
        (r.state || "") +
        " " +
        (r.district || "") +
        " " +
        (r.basin || "") +
        " " +
        (r.sub_basin || "") +
        " " +
        (r.river || "") +
        " " +
        (r.agency || "") +
        " " +
        (r.mode || "") +
        " " +
        (r.source || "")
      ).toLowerCase();
    }

    return {
      columnar: false,
      count: n,
      records: list,
      lat,
      lon,
      searchText,
      basinCounts,
      stateCounts,
      basins: Array.from(basinSet).sort(),
      states: Array.from(stateSet).sort(),
      agencies: Array.from(agencySet).sort(),
      getRecord(idx) {
        return list[idx];
      },
      getCode(idx) {
        return list[idx].id;
      },
      getBasin(idx) {
        return list[idx].basin || null;
      },
      getState(idx) {
        return list[idx].state || null;
      },
      getAgency(idx) {
        return list[idx].agency || null;
      },
      getCategoryValue(idx) {
        if (!catField) return null;
        return list[idx][catField];
      },
      getHoverSummary(idx) {
        const r = list[idx];
        const parts = [r.name];
        if (r.river && r.river !== r.basin) parts.push(r.river);
        if (r.basin) parts.push(r.basin);
        if (r.live_cap_bcm != null) parts.push(r.live_cap_bcm.toFixed(2) + " BCM");
        else if (r.mode) parts.push(r.mode);
        else if (r.frl_m != null) parts.push("FRL " + r.frl_m + " m");
        return parts.join(" · ");
      },
    };
  }

  function clusterPalette(dark, datasetId) {
    if (datasetId === "discharge") {
      return dark
        ? {
            cluster0: "#1e3a8a",
            cluster1: "#1d4ed8",
            cluster2: "#2563eb",
            cluster3: "#3b82f6",
            clusterText0: "#eff6ff",
            clusterTextRest: "#ffffff",
          }
        : {
            cluster0: "#bfdbfe",
            cluster1: "#60a5fa",
            cluster2: "#2563eb",
            cluster3: "#1d4ed8",
            clusterText0: "#0f172a",
            clusterTextRest: "#ffffff",
          };
    }
    return dark
      ? {
          cluster0: "#115e59",
          cluster1: "#0f766e",
          cluster2: "#0d9488",
          cluster3: "#0284c7",
          clusterText0: "#f0fdfa",
          clusterTextRest: "#ffffff",
        }
      : {
          cluster0: "#99f6e4",
          cluster1: "#2dd4bf",
          cluster2: "#0d9488",
          cluster3: "#0f766e",
          clusterText0: "#0f172a",
          clusterTextRest: "#ffffff",
        };
  }

  function themeColors(dark, datasetId) {
    const cl = clusterPalette(dark, datasetId);
    return dark
      ? {
          bg: "#070e1c",
          land: "#111c30",
          outline: "#334155",
          border: "#253954",
          selFill: "#1c4a73",
          selLine: "#60a5fa",
          stroke: "#0b1120",
          selRing: "#ffffff",
          ...cl,
        }
      : {
          bg: "#edf4f8",
          land: "#fcfdff",
          outline: "#94a3b8",
          border: "#b8c7d9",
          selFill: "#dbeafe",
          selLine: "#0f4c81",
          stroke: "#ffffff",
          selRing: "#0f172a",
          ...cl,
        };
  }

  function getRequestedDatasetId(datasets) {
    if (!Array.isArray(datasets) || !datasets.length) return null;
    const valid = new Set(datasets.map((d) => d.id));
    const readParam = (search) => {
      if (!search || typeof URLSearchParams === "undefined") return null;
      const val = new URLSearchParams(search).get("dataset");
      if (!val) return null;
      const trimmed = val.trim();
      return valid.has(trimmed) ? trimmed : null;
    };
    if (typeof window !== "undefined") {
      try {
        const own = window.location ? readParam(window.location.search) : null;
        if (own) return own;
      } catch (_) {}
      try {
        if (window.parent && window.parent !== window && window.parent.location) {
          const fromParent = readParam(window.parent.location.search);
          if (fromParent) return fromParent;
        }
      } catch (_) {}
    }
    return datasets[0].id;
  }

  class ExplorerEngine {
    constructor(options) {
      this.mapEl = options.mapEl;
      this.onChange = options.onChange || function () {};
      this.onHoverStation = options.onHoverStation || function () {};
      this.onHoverArea = options.onHoverArea || function () {};
      this.onLoading = options.onLoading || function () {};
      this.manifest = null;
      this.outlineGeo = null;
      this.basinsGeo = null;
      this.statesGeo = null;
      this.storeCache = {};
      this.dataset = null;
      this.store = null;
      this.filteredIndices = new Int32Array(0);
      this.selectedMask = new Uint8Array(0);
      this.selectedCount = 0;
      this.activeIdx = -1;
      this.hoveredIdx = -1;
      this.selectedBasinId = null;
      this.selectedStateId = null;
      this.basinIdByName = new Map();
      this.stateIdByName = new Map();
      this.filters = { basin: "", state: "", agency: "", parameter: "", category: "", search: "" };
      this.boundaryMode = "basins";
      this.boundaryUserOverride = false;
      this.viewMode = "clusters";
      this.toolMode = "pointer";
      this.datePreset = "2020-2025";
      this.spatialQuery = null;
      this.map = null;
      this.popup = null;
      this.drawState = null;
      this.polyPoints = [];
      this.polyDragging = false;
      this.polyDragStart = null;
      this.radiusTipEl = null;
      this.sourceDirty = { clustered: false, raw: false };
      this.sourcePopulated = { clustered: false, raw: false };
      this._parentThemeObserver = null;
      this._datasetReqId = 0;
      this._loadingDatasetId = null;
    }

    async init() {
      applyTheme(getInitialTheme(), false);
      this._bindParentThemeSync();
      const [manifestRes, outlineRes, statesRes, basinsRes] = await Promise.all([
        fetch("data/manifest.json"),
        fetch("data/india_outline.geojson"),
        fetch("data/states.geojson"),
        fetch("data/basins.geojson"),
      ]);
      this.manifest = await manifestRes.json();
      this.outlineGeo = await outlineRes.json();
      this.statesGeo = await statesRes.json();
      this.statesGeo.features.forEach((f) => {
        if (f.properties && f.properties.state && f.id != null) {
          this.stateIdByName.set(f.properties.state, f.id);
        }
      });
      this.basinsGeo = await basinsRes.json();
      this.basinsGeo.features.forEach((f) => {
        if (f.properties && f.properties.basin && f.id != null) {
          this.basinIdByName.set(f.properties.basin, f.id);
        }
      });
      await this._initMap();
      const initialId = getRequestedDatasetId(this.manifest.datasets);
      if (initialId) {
        await this.setDataset(initialId);
      }
      return this;
    }

    _bindParentThemeSync() {
      try {
        if (
          !window.parent ||
          window.parent === window ||
          !window.parent.document ||
          !window.parent.document.body
        ) {
          return;
        }
        const parentBody = window.parent.document.body;
        const observer = new MutationObserver(() => {
          const next = detectParentTheme();
          if (next && next !== getTheme()) {
            this.setTheme(next, false);
          }
        });
        observer.observe(parentBody, {
          attributes: true,
          attributeFilter: ["data-md-color-scheme"],
        });
        this._parentThemeObserver = observer;
        window.addEventListener("unload", () => observer.disconnect());
      } catch (_) {}
    }

    _buildStyle() {
      const c = themeColors(getTheme() === "dark");
      return {
        version: 8,
        glyphs: "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf",
        sources: {
          "india-outline": { type: "geojson", data: this.outlineGeo },
          basins: { type: "geojson", data: this.basinsGeo },
          states: { type: "geojson", data: this.statesGeo },
          "spatial-shape": { type: "geojson", data: EMPTY_FC },
          "draw-preview": { type: "geojson", data: EMPTY_FC },
          "stations-clustered": {
            type: "geojson",
            data: EMPTY_FC,
            cluster: true,
            clusterRadius: 58,
            clusterMaxZoom: 10,
          },
          "stations-raw": { type: "geojson", data: EMPTY_FC },
          "stations-selected": { type: "geojson", data: EMPTY_FC },
          "stations-hover": { type: "geojson", data: EMPTY_FC },
        },
        layers: [
          {
            id: "bg",
            type: "background",
            paint: { "background-color": c.bg },
          },
          {
            id: "india-fill",
            type: "fill",
            source: "india-outline",
            paint: { "fill-color": c.land, "fill-opacity": 1 },
          },
          {
            id: "basins-fill",
            type: "fill",
            source: "basins",
            layout: { visibility: this.boundaryMode === "basins" ? "visible" : "none" },
            paint: {
              "fill-color": [
                "case",
                ["boolean", ["feature-state", "selected"], false],
                c.selFill,
                c.land,
              ],
              "fill-opacity": [
                "case",
                ["boolean", ["feature-state", "selected"], false],
                0.85,
                0.01,
              ],
            },
          },
          {
            id: "basins-line",
            type: "line",
            source: "basins",
            layout: { visibility: this.boundaryMode === "basins" ? "visible" : "none" },
            paint: {
              "line-color": [
                "case",
                ["boolean", ["feature-state", "selected"], false],
                c.selLine,
                c.border,
              ],
              "line-width": [
                "case",
                ["boolean", ["feature-state", "selected"], false],
                1.8,
                0.85,
              ],
            },
          },
          {
            id: "states-fill",
            type: "fill",
            source: "states",
            layout: { visibility: this.boundaryMode === "states" ? "visible" : "none" },
            paint: {
              "fill-color": [
                "case",
                ["boolean", ["feature-state", "selected"], false],
                c.selFill,
                c.land,
              ],
              "fill-opacity": [
                "case",
                ["boolean", ["feature-state", "selected"], false],
                0.85,
                0.01,
              ],
            },
          },
          {
            id: "states-line",
            type: "line",
            source: "states",
            layout: { visibility: this.boundaryMode === "states" ? "visible" : "none" },
            paint: {
              "line-color": [
                "case",
                ["boolean", ["feature-state", "selected"], false],
                c.selLine,
                c.border,
              ],
              "line-width": [
                "case",
                ["boolean", ["feature-state", "selected"], false],
                1.8,
                0.9,
              ],
            },
          },
          {
            id: "india-border",
            type: "line",
            source: "india-outline",
            paint: {
              "line-color": c.outline,
              "line-width": 1.15,
              "line-opacity": 0.9,
            },
          },
          {
            id: "spatial-fill",
            type: "fill",
            source: "spatial-shape",
            filter: ["==", ["geometry-type"], "Polygon"],
            paint: {
              "fill-color": ["coalesce", ["get", "color"], "#0284c7"],
              "fill-opacity": 0.11,
            },
          },
          {
            id: "spatial-line",
            type: "line",
            source: "spatial-shape",
            filter: ["==", ["geometry-type"], "Polygon"],
            paint: {
              "line-color": ["coalesce", ["get", "color"], "#0284c7"],
              "line-width": 2,
              "line-dasharray": [4, 3],
            },
          },
          {
            id: "spatial-center",
            type: "circle",
            source: "spatial-shape",
            filter: ["==", ["geometry-type"], "Point"],
            paint: {
              "circle-radius": 4.5,
              "circle-color": "#0d9488",
              "circle-stroke-color": "#ffffff",
              "circle-stroke-width": 1.5,
            },
          },
          {
            id: "stations-points",
            type: "circle",
            source: "stations-raw",
            layout: { visibility: "visible" },
            paint: {
              "circle-color": ["get", "color"],
              "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 4.8, 8, 6.4, 12, 8],
              "circle-opacity": 0.92,
              "circle-stroke-color": c.stroke,
              "circle-stroke-width": 1.25,
            },
          },
          {
            id: "stations-cluster-halo",
            type: "circle",
            source: "stations-clustered",
            filter: ["has", "point_count"],
            layout: { visibility: "none" },
            paint: {
              "circle-color": [
                "step",
                ["get", "point_count"],
                c.cluster0,
                100,
                c.cluster1,
                500,
                c.cluster2,
                2500,
                c.cluster3,
              ],
              "circle-radius": [
                "step",
                ["get", "point_count"],
                14,
                100,
                17,
                500,
                20.5,
                2500,
                24.5,
              ],
              "circle-opacity": 0.22,
            },
          },
          {
            id: "stations-clusters",
            type: "circle",
            source: "stations-clustered",
            filter: ["has", "point_count"],
            layout: { visibility: "none" },
            paint: {
              "circle-color": [
                "step",
                ["get", "point_count"],
                c.cluster0,
                100,
                c.cluster1,
                500,
                c.cluster2,
                2500,
                c.cluster3,
              ],
              "circle-radius": [
                "step",
                ["get", "point_count"],
                10,
                100,
                13,
                500,
                16.5,
                2500,
                20,
              ],
              "circle-stroke-color": c.stroke,
              "circle-stroke-width": 1.5,
            },
          },
          {
            id: "stations-cluster-count",
            type: "symbol",
            source: "stations-clustered",
            filter: ["has", "point_count"],
            layout: {
              visibility: "none",
              "text-field": ["get", "point_count_abbreviated"],
              "text-font": ["Open Sans Semibold"],
              "text-size": ["step", ["get", "point_count"], 10, 100, 10.5, 500, 11, 2500, 11.5],
              "text-allow-overlap": true,
            },
            paint: {
              "text-color": [
                "step",
                ["get", "point_count"],
                c.clusterText0,
                100,
                c.clusterTextRest,
              ],
            },
          },
          {
            id: "stations-unclustered",
            type: "circle",
            source: "stations-clustered",
            filter: ["!", ["has", "point_count"]],
            layout: { visibility: "none" },
            paint: {
              "circle-color": ["get", "color"],
              "circle-radius": ["interpolate", ["linear"], ["zoom"], 4, 3.6, 9, 4.8, 12, 6.4],
              "circle-opacity": 0.92,
              "circle-stroke-color": c.stroke,
              "circle-stroke-width": 1.15,
            },
          },
          {
            id: "stations-selected",
            type: "circle",
            source: "stations-selected",
            paint: {
              "circle-color": ["get", "color"],
              "circle-radius": ["case", ["boolean", ["get", "active"], false], 7.4, 6.8],
              "circle-stroke-color": [
                "case",
                ["boolean", ["get", "active"], false],
                "#f43f5e",
                c.selRing,
              ],
              "circle-stroke-width": 2.3,
              "circle-opacity": 1,
            },
          },
          {
            id: "stations-hover",
            type: "circle",
            source: "stations-hover",
            paint: {
              "circle-color": ["get", "color"],
              "circle-radius": 8.2,
              "circle-opacity": 0.28,
              "circle-stroke-color": c.selLine,
              "circle-stroke-width": 2,
            },
          },
          {
            id: "draw-fill",
            type: "fill",
            source: "draw-preview",
            filter: ["==", ["geometry-type"], "Polygon"],
            paint: {
              "fill-color": ["coalesce", ["get", "color"], "#0284c7"],
              "fill-opacity": 0.12,
            },
          },
          {
            id: "draw-line",
            type: "line",
            source: "draw-preview",
            filter: ["in", ["geometry-type"], ["literal", ["Polygon", "LineString"]]],
            paint: {
              "line-color": ["coalesce", ["get", "color"], "#0284c7"],
              "line-width": 2,
              "line-dasharray": [4, 3],
            },
          },
          {
            id: "draw-vertices",
            type: "circle",
            source: "draw-preview",
            filter: ["==", ["geometry-type"], "Point"],
            paint: {
              "circle-radius": ["case", ["boolean", ["get", "first"], false], 5.5, 3.8],
              "circle-color": ["coalesce", ["get", "color"], "#7c3aed"],
              "circle-stroke-color": "#ffffff",
              "circle-stroke-width": 1.5,
            },
          },
        ],
      };
    }

    _initMap() {
      return new Promise((resolve) => {
        this.map = new maplibregl.Map({
          container: this.mapEl,
          style: this._buildStyle(),
          center: INDIA_CENTER,
          zoom: INDIA_ZOOM,
          minZoom: 2.5,
          maxZoom: 14,
          dragRotate: false,
          pitchWithRotate: false,
          boxZoom: false,
          attributionControl: false,
        });
        this.map.addControl(
          new maplibregl.NavigationControl({ showCompass: false }),
          "bottom-right"
        );
        this._replacingPopup = false;
        this.popup = this._makePopup();
        this.map.on("load", () => {
          this.map.fitBounds(INDIA_BOUNDS, { padding: INDIA_FIT_PADDING, duration: 0 });
          this._bindMapEvents();
          resolve();
        });
      });
    }

    isDense() {
      if (this.dataset && (this.dataset.cluster === false || this.dataset.id === "discharge")) {
        return false;
      }
      return Boolean(this.filteredIndices && this.filteredIndices.length > CLUSTER_THRESHOLD);
    }

    colorForIdx(idx) {
      const ds = this.dataset;
      if (!ds || !ds.categoryField) return ds ? ds.accent : "#0284c7";
      const val = this.store.getCategoryValue(idx);
      const hit = ds.categories.find((c) => c.value === val || String(c.value) === String(val));
      return hit ? hit.color : ds.accent;
    }

    categoryLabelForIdx(idx) {
      const ds = this.dataset;
      if (!ds || !ds.categoryField) return null;
      const val = this.store.getCategoryValue(idx);
      const hit = ds.categories.find((c) => c.value === val || String(c.value) === String(val));
      return hit ? hit.label : String(val);
    }

    cancelPendingDataset() {
      if (this._loadingDatasetId) {
        this._datasetReqId++;
        this._loadingDatasetId = null;
        this.onLoading(false, "");
      }
    }

    async setDataset(datasetId) {
      const ds = this.manifest.datasets.find((d) => d.id === datasetId);
      if (!ds) return;
      if (this._loadingDatasetId === datasetId) return;
      const reqId = ++this._datasetReqId;

      if (!this.storeCache[datasetId]) {
        this._loadingDatasetId = datasetId;
        this.onLoading(true, `Loading ${ds.label}…`);
        try {
          const raw = await fetchDatasetPayload(ds, (msg) => {
            if (reqId === this._datasetReqId) this.onLoading(true, msg);
          });
          this.storeCache[datasetId] = buildDatasetStore(ds, raw);
        } catch (_) {
          if (reqId === this._datasetReqId) {
            showToast(
              `${ds.label} data is unavailable offline. Build local assets or connect to load.`,
              4200
            );
          }
          return;
        } finally {
          if (reqId === this._datasetReqId) {
            this._loadingDatasetId = null;
            this.onLoading(false, "");
          }
        }
      } else {
        this._loadingDatasetId = null;
        this.onLoading(false, "");
      }

      if (reqId !== this._datasetReqId) return;

      this.dataset = ds;
      if (ds.id === "groundwater") this.datePreset = "2023";
      else if (ds.id === "discharge") this.datePreset = "2024-2025";
      else if (ds.id === "reservoir_operations") this.datePreset = "current";
      else this.datePreset = "2020-2025";

      this.store = this.storeCache[datasetId];
      this.selectedMask = new Uint8Array(this.store.count);
      this.selectedCount = 0;
      this.activeIdx = -1;
      this.hoveredIdx = -1;
      this._setHoverIdx(-1);
      this.filters = { basin: "", state: "", agency: "", parameter: "", category: "", search: "" };
      this.spatialQuery = null;
      this.viewMode = "clusters";
      this._clearSpatialGraphics();
      this.setToolMode("pointer");
      this.popup.remove();
      this._syncClusterColors();
      if (!this.boundaryUserOverride) {
        this.boundaryMode =
          ds.id === "discharge" || ds.id === "swq" || ds.id === "gwq"
            ? "basins"
            : "states";
        this._applyBoundaryVisibility();
      }
      this._syncBoundarySelectionStates();
      this._applyFilters();
      this._emit("dataset");
    }

    _applyBoundaryVisibility() {
      this._clearBoundaryHover();
      const bVis = this.boundaryMode === "basins" ? "visible" : "none";
      const sVis = this.boundaryMode === "states" ? "visible" : "none";
      this.map.setLayoutProperty("basins-fill", "visibility", bVis);
      this.map.setLayoutProperty("basins-line", "visibility", bVis);
      this.map.setLayoutProperty("states-fill", "visibility", sVis);
      this.map.setLayoutProperty("states-line", "visibility", sVis);
    }

    async setBoundaryMode(mode, isUser = true) {
      if (isUser) this.boundaryUserOverride = true;
      this.boundaryMode = mode;
      if (mode === "states" && !this.statesGeo) {
        this.onLoading(true, "Loading official state boundaries…");
        try {
          const res = await fetch(this.manifest.states_file || "data/states.geojson");
          this.statesGeo = await res.json();
          this.statesGeo.features.forEach((f) => {
            if (f.properties && f.properties.state && f.id != null) {
              this.stateIdByName.set(f.properties.state, f.id);
            }
          });
          this.map.getSource("states").setData(this.statesGeo);
        } finally {
          this.onLoading(false, "");
        }
      }
      this._applyBoundaryVisibility();
      this._syncBoundarySelectionStates();
      this._emit("boundary");
    }

    setViewMode(mode) {
      this.viewMode = mode;
      this._setHoverIdx(-1);
      this.onHoverStation(null, null);
      this._syncStationLayerModes();
      this._emit("view");
    }

    setDatePreset(preset) {
      this.datePreset = preset;
      this._emit("preset");
    }

    setFilter(key, value, zoomToArea) {
      this.filters[key] = value || "";
      this._applyFilters();
      if (this.spatialQuery) {
        this._recomputeSpatialSelection();
      }
      this._syncBoundarySelectionStates();
      if (zoomToArea && value) {
        this._zoomToFilteredArea(key, value);
      }
      this._emit("filter");
    }

    clearFilters(resetCamera) {
      this.filters = { basin: "", state: "", agency: "", parameter: "", category: "", search: "" };
      this._applyFilters();
      if (this.spatialQuery) {
        this._recomputeSpatialSelection();
      }
      this._syncBoundarySelectionStates();
      if (resetCamera) this.resetView();
      this._emit("filter");
    }

    _syncBoundarySelectionStates() {
      if (this.selectedBasinId != null) {
        this.map.setFeatureState({ source: "basins", id: this.selectedBasinId }, { selected: false });
        this.selectedBasinId = null;
      }
      if (this.filters.basin && this.basinIdByName.has(this.filters.basin)) {
        this.selectedBasinId = this.basinIdByName.get(this.filters.basin);
        this.map.setFeatureState({ source: "basins", id: this.selectedBasinId }, { selected: true });
      }
      if (this.selectedStateId != null && this.statesGeo) {
        this.map.setFeatureState({ source: "states", id: this.selectedStateId }, { selected: false });
        this.selectedStateId = null;
      }
      if (this.filters.state && this.stateIdByName.has(this.filters.state)) {
        this.selectedStateId = this.stateIdByName.get(this.filters.state);
        this.map.setFeatureState({ source: "states", id: this.selectedStateId }, { selected: true });
      }
    }

    _clearBoundaryHover() {
      this.onHoverArea(null);
    }

    _zoomToFilteredArea(key, name) {
      const geo = key === "basin" ? this.basinsGeo : key === "state" ? this.statesGeo : null;
      if (!geo) return;
      const matches = geo.features.filter((f) => f.properties && f.properties[key] === name);
      const b = geojsonBounds(matches);
      if (b) {
        this.map.fitBounds(b, { padding: 56, maxZoom: 7.5, duration: 500 });
      }
    }

    _buildFilteredGeoJson() {
      const store = this.store;
      const indices = this.filteredIndices;
      const feats = new Array(indices.length);
      for (let i = 0; i < indices.length; i++) {
        const idx = indices[i];
        feats[i] = {
          type: "Feature",
          properties: { idx, color: this.colorForIdx(idx) },
          geometry: { type: "Point", coordinates: [store.lon[idx], store.lat[idx]] },
        };
      }
      return { type: "FeatureCollection", features: feats };
    }

    _applyFilters() {
      const store = this.store;
      if (!store) return;
      const f = this.filters;
      const q = f.search.trim().toLowerCase();
      const catField = this.dataset.categoryField;
      const n = store.count;
      const buf = new Int32Array(n);
      let k = 0;

      for (let i = 0; i < n; i++) {
        if (f.basin && store.getBasin(i) !== f.basin) continue;
        if (f.state && store.getState(i) !== f.state) continue;
        if (f.agency && store.getAgency && store.getAgency(i) !== f.agency) continue;
        if (f.parameter && store.hasParameter && !store.hasParameter(i, f.parameter)) continue;
        if (f.category && catField && String(store.getCategoryValue(i)) !== f.category) continue;
        if (q && !store.searchText[i].includes(q)) continue;
        buf[k++] = i;
      }

      this.filteredIndices = buf.subarray(0, k);
      this.sourceDirty.clustered = true;
      this.sourceDirty.raw = true;
      this._syncStationLayerModes();
      this._syncSelectedSource();
    }

    _syncStationLayerModes() {
      const dense = this.isDense();
      const showCluster = dense && this.viewMode === "clusters";
      const showPoints = !dense || this.viewMode === "dots";

      if (!dense && this.sourcePopulated.clustered) {
        this.map.getSource("stations-clustered").setData(EMPTY_FC);
        this.sourcePopulated.clustered = false;
        this.sourceDirty.clustered = true;
      }
      if (showCluster && this.sourceDirty.clustered) {
        this.map.getSource("stations-clustered").setData(this._buildFilteredGeoJson());
        this.sourcePopulated.clustered = true;
        this.sourceDirty.clustered = false;
      }
      if (showPoints && this.sourceDirty.raw) {
        this.map.getSource("stations-raw").setData(this._buildFilteredGeoJson());
        this.sourcePopulated.raw = true;
        this.sourceDirty.raw = false;
      }

      const cVis = showCluster ? "visible" : "none";
      this.map.setLayoutProperty("stations-cluster-halo", "visibility", cVis);
      this.map.setLayoutProperty("stations-clusters", "visibility", cVis);
      this.map.setLayoutProperty("stations-cluster-count", "visibility", cVis);
      this.map.setLayoutProperty("stations-unclustered", "visibility", cVis);
      this.map.setLayoutProperty("stations-points", "visibility", showPoints ? "visible" : "none");

      if (showPoints) {
        if (this.filteredIndices.length > 5000) {
          this.map.setPaintProperty("stations-points", "circle-radius", [
            "interpolate",
            ["linear"],
            ["zoom"],
            4,
            1.8,
            7,
            3.1,
            11,
            5.5,
          ]);
          this.map.setPaintProperty("stations-points", "circle-opacity", 0.78);
          this.map.setPaintProperty("stations-points", "circle-stroke-width", [
            "interpolate",
            ["linear"],
            ["zoom"],
            4,
            0,
            8,
            0.65,
            11,
            1.2,
          ]);
        } else if (this.filteredIndices.length > CLUSTER_THRESHOLD) {
          this.map.setPaintProperty("stations-points", "circle-radius", [
            "interpolate",
            ["linear"],
            ["zoom"],
            4,
            3.4,
            8,
            5.2,
            12,
            7.2,
          ]);
          this.map.setPaintProperty("stations-points", "circle-opacity", 0.88);
          this.map.setPaintProperty("stations-points", "circle-stroke-width", 0.9);
        } else {
          this.map.setPaintProperty("stations-points", "circle-radius", [
            "interpolate",
            ["linear"],
            ["zoom"],
            4,
            4.8,
            8,
            6.4,
            12,
            8,
          ]);
          this.map.setPaintProperty("stations-points", "circle-opacity", 0.92);
          this.map.setPaintProperty("stations-points", "circle-stroke-width", 1.25);
        }
      }
    }

    _syncSelectedSource() {
      const store = this.store;
      if (!store) return;
      const feats = [];
      const limit = 2500;
      if (this.selectedCount <= limit) {
        for (let i = 0; i < this.selectedMask.length; i++) {
          if (this.selectedMask[i] === 1) {
            feats.push({
              type: "Feature",
              properties: { idx: i, color: this.colorForIdx(i), active: i === this.activeIdx },
              geometry: { type: "Point", coordinates: [store.lon[i], store.lat[i]] },
            });
          }
        }
      }
      if (this.activeIdx >= 0 && (this.selectedMask[this.activeIdx] !== 1 || this.selectedCount > limit)) {
        const i = this.activeIdx;
        feats.push({
          type: "Feature",
          properties: { idx: i, color: this.colorForIdx(i), active: true },
          geometry: { type: "Point", coordinates: [store.lon[i], store.lat[i]] },
        });
      }
      this.map.getSource("stations-selected").setData({
        type: "FeatureCollection",
        features: feats,
      });
    }

    _setHoverIdx(idx) {
      if (this.hoveredIdx === idx) return;
      this.hoveredIdx = idx;
      if (idx < 0 || !this.store) {
        this.map.getSource("stations-hover").setData(EMPTY_FC);
        return;
      }
      this.map.getSource("stations-hover").setData({
        type: "FeatureCollection",
        features: [
          {
            type: "Feature",
            properties: { color: this.colorForIdx(idx) },
            geometry: { type: "Point", coordinates: [this.store.lon[idx], this.store.lat[idx]] },
          },
        ],
      });
    }

    _syncClusterColors() {
      if (!this.map || !this.map.isStyleLoaded()) return;
      const cl = clusterPalette(getTheme() === "dark", this.dataset ? this.dataset.id : null);
      const stepColor = [
        "step",
        ["get", "point_count"],
        cl.cluster0,
        100,
        cl.cluster1,
        500,
        cl.cluster2,
        2500,
        cl.cluster3,
      ];
      this.map.setPaintProperty("stations-cluster-halo", "circle-color", stepColor);
      this.map.setPaintProperty("stations-clusters", "circle-color", stepColor);
      this.map.setPaintProperty("stations-cluster-count", "text-color", [
        "step",
        ["get", "point_count"],
        cl.clusterText0,
        100,
        cl.clusterTextRest,
      ]);
    }

    setTheme(theme, persist) {
      const next = theme === "dark" ? "dark" : "light";
      applyTheme(next, Boolean(persist));
      if (this.map && this.map.isStyleLoaded()) {
        const c = themeColors(next === "dark", this.dataset ? this.dataset.id : null);
        this.map.setPaintProperty("bg", "background-color", c.bg);
        this.map.setPaintProperty("india-fill", "fill-color", c.land);
        this.map.setPaintProperty("india-border", "line-color", c.outline);
        ["basins", "states"].forEach((key) => {
          this.map.setPaintProperty(`${key}-fill`, "fill-color", [
            "case",
            ["boolean", ["feature-state", "selected"], false],
            c.selFill,
            c.land,
          ]);
          this.map.setPaintProperty(`${key}-line`, "line-color", [
            "case",
            ["boolean", ["feature-state", "selected"], false],
            c.selLine,
            c.border,
          ]);
        });
        const stepColor = [
          "step",
          ["get", "point_count"],
          c.cluster0,
          100,
          c.cluster1,
          500,
          c.cluster2,
          2500,
          c.cluster3,
        ];
        this.map.setPaintProperty("stations-cluster-halo", "circle-color", stepColor);
        this.map.setPaintProperty("stations-clusters", "circle-color", stepColor);
        this.map.setPaintProperty("stations-clusters", "circle-stroke-color", c.stroke);
        this.map.setPaintProperty("stations-cluster-count", "text-color", [
          "step",
          ["get", "point_count"],
          c.clusterText0,
          100,
          c.clusterTextRest,
        ]);
        this.map.setPaintProperty("stations-unclustered", "circle-stroke-color", c.stroke);
        this.map.setPaintProperty("stations-points", "circle-stroke-color", c.stroke);
        this.map.setPaintProperty("stations-selected", "circle-stroke-color", [
          "case",
          ["boolean", ["get", "active"], false],
          "#f43f5e",
          c.selRing,
        ]);
        this.map.setPaintProperty("stations-hover", "circle-stroke-color", c.selLine);
      }
      this._emit("theme");
      return next;
    }

    toggleTheme() {
      const next = getTheme() === "dark" ? "light" : "dark";
      return this.setTheme(next, true);
    }

    resetView() {
      this.map.fitBounds(INDIA_BOUNDS, { padding: INDIA_FIT_PADDING, duration: 480 });
    }

    _selectWhere(predicate) {
      this.spatialQuery = null;
      this._clearSpatialGraphics();
      this.selectedMask.fill(0);
      let cnt = 0;
      const indices = this.filteredIndices;
      for (let i = 0; i < indices.length; i++) {
        const idx = indices[i];
        if (predicate(idx)) {
          this.selectedMask[idx] = 1;
          cnt++;
        }
      }
      this.selectedCount = cnt;
      this._syncSelectedSource();
      this._emit("selection");
    }

    toggleSelectIdx(idx) {
      if (this.spatialQuery) {
        this.spatialQuery = null;
        this._clearSpatialGraphics();
      }
      if (this.selectedMask[idx] === 1) {
        this.selectedMask[idx] = 0;
        this.selectedCount = Math.max(0, this.selectedCount - 1);
      } else {
        this.selectedMask[idx] = 1;
        this.selectedCount++;
      }
      this._syncSelectedSource();
      if (this.activeIdx === idx && this.popup.isOpen()) {
        this._openStationPopup(idx);
      }
      this._emit("selection");
    }

    clearSelection() {
      if (this.selectedMask) this.selectedMask.fill(0);
      this.selectedCount = 0;
      this.activeIdx = -1;
      this.spatialQuery = null;
      this._clearSpatialGraphics();
      this.popup.remove();
      this._syncSelectedSource();
      this._emit("selection");
    }

    setToolMode(mode) {
      this.toolMode = mode;
      this._clearDrawPreview();
      this.polyPoints = [];
      this.polyDragging = false;
      this.drawState = null;
      const canvas = this.map.getCanvas();
      canvas.style.cursor = mode === "pointer" ? "" : "crosshair";
      if (mode !== "pointer") {
        this.map.dragPan.disable();
        this._setHoverIdx(-1);
        this._clearBoundaryHover();
        this.onHoverStation(null, null);
      } else {
        this.map.dragPan.enable();
      }
      if (mode === "polygon") {
        this.map.doubleClickZoom.disable();
      } else {
        this.map.doubleClickZoom.enable();
      }
      this._emit("tool");
    }

    _clearSpatialGraphics() {
      if (this.map && this.map.getSource("spatial-shape")) {
        this.map.getSource("spatial-shape").setData(EMPTY_FC);
      }
    }

    _clearDrawPreview() {
      if (this.map && this.map.getSource("draw-preview")) {
        this.map.getSource("draw-preview").setData(EMPTY_FC);
      }
      this._hideRadiusTip();
    }

    _showRadiusTip(point, km) {
      if (!this.radiusTipEl) {
        this.radiusTipEl = document.createElement("div");
        this.radiusTipEl.className = "cursor-km-tip";
        this.map.getContainer().appendChild(this.radiusTipEl);
      }
      this.radiusTipEl.textContent = `${Math.round(km)} km`;
      this.radiusTipEl.style.left = point.x + 14 + "px";
      this.radiusTipEl.style.top = point.y - 12 + "px";
      this.radiusTipEl.style.display = "block";
    }

    _hideRadiusTip() {
      if (this.radiusTipEl) this.radiusTipEl.style.display = "none";
    }

    _drawSpatialGraphic() {
      if (!this.spatialQuery) {
        this._clearSpatialGraphics();
        return;
      }
      const q = this.spatialQuery;
      const feats = [];
      if (q.type === "bbox") {
        const [minLon, minLat, maxLon, maxLat] = q.bounds;
        feats.push({
          type: "Feature",
          properties: { color: "#0284c7" },
          geometry: {
            type: "Polygon",
            coordinates: [
              [
                [minLon, minLat],
                [maxLon, minLat],
                [maxLon, maxLat],
                [minLon, maxLat],
                [minLon, minLat],
              ],
            ],
          },
        });
      } else if (q.type === "near") {
        const poly = makeGeodesicCircle(q.lat, q.lon, q.radiusKm, 72);
        poly.properties = { color: "#0d9488" };
        feats.push(poly);
        feats.push({
          type: "Feature",
          properties: {},
          geometry: { type: "Point", coordinates: [q.lon, q.lat] },
        });
      } else if (q.type === "polygon") {
        const closed = q.ring.concat([q.ring[0]]);
        feats.push({
          type: "Feature",
          properties: { color: "#7c3aed" },
          geometry: { type: "Polygon", coordinates: [closed] },
        });
      }
      this.map.getSource("spatial-shape").setData({
        type: "FeatureCollection",
        features: feats,
      });
    }

    _recomputeSpatialSelection() {
      if (!this.spatialQuery || !this.store) return;
      const q = this.spatialQuery;
      const store = this.store;
      const indices = this.filteredIndices;
      this.selectedMask.fill(0);
      let cnt = 0;

      if (q.type === "bbox") {
        const [minLon, minLat, maxLon, maxLat] = q.bounds;
        for (let i = 0; i < indices.length; i++) {
          const idx = indices[i];
          const la = store.lat[idx];
          const lo = store.lon[idx];
          if (lo >= minLon && lo <= maxLon && la >= minLat && la <= maxLat) {
            this.selectedMask[idx] = 1;
            cnt++;
          }
        }
      } else if (q.type === "near") {
        const latDeg = q.radiusKm / 110.574;
        const lonDeg = q.radiusKm / (111.32 * Math.max(0.2, Math.cos((q.lat * Math.PI) / 180)));
        const minLat = q.lat - latDeg;
        const maxLat = q.lat + latDeg;
        const minLon = q.lon - lonDeg;
        const maxLon = q.lon + lonDeg;
        for (let i = 0; i < indices.length; i++) {
          const idx = indices[i];
          const la = store.lat[idx];
          const lo = store.lon[idx];
          if (la < minLat || la > maxLat || lo < minLon || lo > maxLon) continue;
          if (haversineKm(q.lat, q.lon, la, lo) <= q.radiusKm) {
            this.selectedMask[idx] = 1;
            cnt++;
          }
        }
      } else if (q.type === "polygon") {
        const ring = q.ring;
        const [minLon, minLat, maxLon, maxLat] = q.bounds;
        for (let i = 0; i < indices.length; i++) {
          const idx = indices[i];
          const la = store.lat[idx];
          const lo = store.lon[idx];
          if (lo < minLon || lo > maxLon || la < minLat || la > maxLat) continue;
          if (pointInPolygon(lo, la, ring)) {
            this.selectedMask[idx] = 1;
            cnt++;
          }
        }
      }

      this.selectedCount = cnt;
      this._syncSelectedSource();
    }

    setRadiusKm(km) {
      if (!this.spatialQuery || this.spatialQuery.type !== "near") return;
      this.spatialQuery.radiusKm = Math.max(5, Math.round(Number(km) || 50));
      this._drawSpatialGraphic();
      this._recomputeSpatialSelection();
      this._emit("selection");
    }

    _renderPolygonPreview(cursorCoord) {
      if (!this.polyPoints.length) {
        this._clearDrawPreview();
        return;
      }
      const pts = cursorCoord ? this.polyPoints.concat([cursorCoord]) : this.polyPoints;
      const feats = [];
      if (pts.length >= 3) {
        feats.push({
          type: "Feature",
          properties: { color: "#7c3aed" },
          geometry: { type: "Polygon", coordinates: [pts.concat([pts[0]])] },
        });
      } else if (pts.length === 2) {
        feats.push({
          type: "Feature",
          properties: { color: "#7c3aed" },
          geometry: { type: "LineString", coordinates: pts },
        });
      }
      for (let i = 0; i < this.polyPoints.length; i++) {
        feats.push({
          type: "Feature",
          properties: { color: i === 0 ? "#0f4c81" : "#7c3aed", first: i === 0 },
          geometry: { type: "Point", coordinates: this.polyPoints[i] },
        });
      }
      this.map.getSource("draw-preview").setData({
        type: "FeatureCollection",
        features: feats,
      });
    }

    _finishPolygon(coords) {
      if (coords.length < 3) {
        this._clearDrawPreview();
        this.polyPoints = [];
        return;
      }
      let minLon = Infinity;
      let maxLon = -Infinity;
      let minLat = Infinity;
      let maxLat = -Infinity;
      for (let i = 0; i < coords.length; i++) {
        if (coords[i][0] < minLon) minLon = coords[i][0];
        if (coords[i][0] > maxLon) maxLon = coords[i][0];
        if (coords[i][1] < minLat) minLat = coords[i][1];
        if (coords[i][1] > maxLat) maxLat = coords[i][1];
      }
      this.spatialQuery = {
        type: "polygon",
        ring: coords.slice(),
        bounds: [minLon, minLat, maxLon, maxLat],
      };
      this._clearDrawPreview();
      this.polyPoints = [];
      this._drawSpatialGraphic();
      this._recomputeSpatialSelection();
      this.setToolMode("pointer");
      showToast(`Selected ${formatNum(this.selectedCount)} inside polygon`);
      this._emit("selection");
    }

    _makePopup(anchor) {
      const opts = {
        closeButton: true,
        closeOnClick: false,
        maxWidth: "320px",
        offset: 12,
      };
      if (anchor) opts.anchor = anchor;
      const popup = new maplibregl.Popup(opts);
      popup.on("close", () => {
        if (this._replacingPopup) return;
        if (this.activeIdx >= 0) {
          this.activeIdx = -1;
          this._syncSelectedSource();
          this._emit("inspect");
        }
      });
      return popup;
    }

    _pickPopupAnchor(lngLat, width, height) {
      const pt = this.map.project(lngLat);
      const mapW = this.mapEl.clientWidth;
      const mapH = this.mapEl.clientHeight;
      const safeLeft = 64;
      const safeRight = mapW - 58;
      const safeTop = 64;
      const safeBottom = mapH - (this.selectedCount > 0 ? 80 : 24);
      const gap = 14;
      const candidates = [
        { anchor: "bottom", l: pt.x - width / 2, t: pt.y - gap - height, r: pt.x + width / 2, b: pt.y - gap },
        { anchor: "top", l: pt.x - width / 2, t: pt.y + gap, r: pt.x + width / 2, b: pt.y + gap + height },
        { anchor: "left", l: pt.x + gap, t: pt.y - height / 2, r: pt.x + gap + width, b: pt.y + height / 2 },
        { anchor: "right", l: pt.x - gap - width, t: pt.y - height / 2, r: pt.x - gap, b: pt.y + height / 2 },
        { anchor: "bottom-left", l: pt.x + gap, t: pt.y - gap - height, r: pt.x + gap + width, b: pt.y - gap },
        { anchor: "bottom-right", l: pt.x - gap - width, t: pt.y - gap - height, r: pt.x - gap, b: pt.y - gap },
        { anchor: "top-left", l: pt.x + gap, t: pt.y + gap, r: pt.x + gap + width, b: pt.y + gap + height },
        { anchor: "top-right", l: pt.x - gap - width, t: pt.y + gap, r: pt.x - gap, b: pt.y + gap + height },
      ];
      let best = candidates[0];
      let bestOverflow = Infinity;
      for (let i = 0; i < candidates.length; i++) {
        const c = candidates[i];
        const ov =
          Math.max(0, safeLeft - c.l) +
          Math.max(0, c.r - safeRight) +
          Math.max(0, safeTop - c.t) +
          Math.max(0, c.b - safeBottom);
        if (ov === 0) return { anchor: c.anchor, overflow: 0 };
        if (ov < bestOverflow) {
          bestOverflow = ov;
          best = c;
        }
      }
      return { anchor: best.anchor, overflow: bestOverflow };
    }

    _panPopupIntoView() {
      requestAnimationFrame(() => {
        if (!this.popup || !this.popup.isOpen()) return;
        const popupEl = this.popup.getElement();
        if (!popupEl || !this.mapEl) return;
        const mapRect = this.mapEl.getBoundingClientRect();
        const popRect = popupEl.getBoundingClientRect();
        const padTop = 64;
        const padBottom = this.selectedCount > 0 ? 80 : 24;
        const padLeft = 64;
        const padRight = 58;
        let dx = 0;
        let dy = 0;
        if (popRect.bottom > mapRect.bottom - padBottom) {
          dy = popRect.bottom - (mapRect.bottom - padBottom);
        } else if (popRect.top < mapRect.top + padTop) {
          dy = popRect.top - (mapRect.top + padTop);
        }
        if (popRect.right > mapRect.right - padRight) {
          dx = popRect.right - (mapRect.right - padRight);
        } else if (popRect.left < mapRect.left + padLeft) {
          dx = popRect.left - (mapRect.left + padLeft);
        }
        if (dx !== 0 || dy !== 0) {
          this.map.panBy([dx, dy], { duration: 220 });
        }
      });
    }

    _openStationPopup(idx) {
      this.activeIdx = idx;
      this._syncSelectedSource();
      const lngLat = [this.store.lon[idx], this.store.lat[idx]];
      const html = this.renderPopupHtml(idx);
      this._replacingPopup = true;
      if (this.popup) this.popup.remove();
      const probe = this._makePopup("top");
      probe.setLngLat(lngLat).setHTML(html).addTo(this.map);
      const probeEl = probe.getElement();
      const w = probeEl ? probeEl.offsetWidth || 300 : 300;
      const h = probeEl ? probeEl.offsetHeight || 320 : 320;
      const pick = this._pickPopupAnchor(lngLat, w, h);
      if (pick.anchor === "top") {
        this.popup = probe;
      } else {
        probe.remove();
        this.popup = this._makePopup(pick.anchor);
        this.popup.setLngLat(lngLat).setHTML(html).addTo(this.map);
      }
      this._replacingPopup = false;
      if (pick.overflow > 0) {
        this._panPopupIntoView();
      }
      this._emit("inspect");
    }

    _visibleStationLayers() {
      const dense = this.isDense();
      if (dense && this.viewMode === "clusters") {
        return ["stations-selected", "stations-unclustered", "stations-clusters"];
      }
      return ["stations-selected", "stations-points"];
    }

    _bindMapEvents() {
      const self = this;

      this.map.on("mousemove", (e) => {
        if (self.toolMode === "box" && self.drawState) {
          const s = self.drawState.start;
          const minLon = Math.min(s.lng, e.lngLat.lng);
          const maxLon = Math.max(s.lng, e.lngLat.lng);
          const minLat = Math.min(s.lat, e.lngLat.lat);
          const maxLat = Math.max(s.lat, e.lngLat.lat);
          self.map.getSource("draw-preview").setData({
            type: "FeatureCollection",
            features: [
              {
                type: "Feature",
                properties: { color: "#0284c7" },
                geometry: {
                  type: "Polygon",
                  coordinates: [
                    [
                      [minLon, minLat],
                      [maxLon, minLat],
                      [maxLon, maxLat],
                      [minLon, maxLat],
                      [minLon, minLat],
                    ],
                  ],
                },
              },
            ],
          });
          return;
        }

        if (self.toolMode === "radius" && self.drawState) {
          const s = self.drawState.start;
          const km = Math.max(5, haversineKm(s.lat, s.lng, e.lngLat.lat, e.lngLat.lng));
          const circle = makeGeodesicCircle(s.lat, s.lng, km, 64);
          circle.properties = { color: "#0d9488" };
          self.map.getSource("draw-preview").setData({
            type: "FeatureCollection",
            features: [
              circle,
              {
                type: "Feature",
                properties: { color: "#0d9488", first: true },
                geometry: { type: "Point", coordinates: [s.lng, s.lat] },
              },
            ],
          });
          self._showRadiusTip(e.point, km);
          return;
        }

        if (self.toolMode === "polygon") {
          if (self.polyDragging && self.polyDragStart) {
            const dist = Math.hypot(
              e.point.x - self.polyDragStart.x,
              e.point.y - self.polyDragStart.y
            );
            if (dist > 8) {
              const last = self.polyPoints[self.polyPoints.length - 1];
              const lastPx = last ? self.map.project(last) : null;
              if (!lastPx || Math.hypot(e.point.x - lastPx.x, e.point.y - lastPx.y) > 10) {
                self.polyPoints.push([e.lngLat.lng, e.lngLat.lat]);
                self._renderPolygonPreview(null);
              }
            }
          } else if (self.polyPoints.length > 0) {
            self._renderPolygonPreview([e.lngLat.lng, e.lngLat.lat]);
          }
          return;
        }

        if (self.toolMode !== "pointer") return;

        const hitLayers = self._visibleStationLayers();
        const stHits = self.map.queryRenderedFeatures(e.point, { layers: hitLayers });
        const canvas = self.map.getCanvas();
        if (stHits.length > 0) {
          const top = stHits[0];
          canvas.style.cursor = "pointer";
          if (top.properties && top.properties.cluster) {
            self._setHoverIdx(-1);
            const cnt = top.properties.point_count;
            self.onHoverStation(
              `${formatNum(cnt)} ${self.dataset.unit_plural} · click to zoom`,
              e.point
            );
          } else if (top.properties && top.properties.idx != null) {
            const idx = Number(top.properties.idx);
            self._setHoverIdx(idx);
            self.onHoverStation(self.store.getHoverSummary(idx), e.point);
          }
          return;
        }

        self._setHoverIdx(-1);
        self.onHoverStation(null, null);

        if (self.boundaryMode === "basins") {
          const bHits = self.map.queryRenderedFeatures(e.point, { layers: ["basins-fill"] });
          if (bHits.length > 0 && bHits[0].properties && bHits[0].properties.basin) {
            const name = bHits[0].properties.basin;
            const cnt = self.store ? self.store.basinCounts[name] || 0 : 0;
            const unit = self.dataset ? (cnt === 1 ? self.dataset.unit_singular : self.dataset.unit_plural) : "items";
            self.onHoverArea(`${name} · ${formatNum(cnt)} ${unit}`);
            canvas.style.cursor = "pointer";
            return;
          }
        } else if (self.boundaryMode === "states" && self.statesGeo) {
          const sHits = self.map.queryRenderedFeatures(e.point, { layers: ["states-fill"] });
          if (sHits.length > 0 && sHits[0].properties && sHits[0].properties.state) {
            const name = sHits[0].properties.state;
            const cnt = self.store ? self.store.stateCounts[name] || 0 : 0;
            const unit = self.dataset ? (cnt === 1 ? self.dataset.unit_singular : self.dataset.unit_plural) : "items";
            self.onHoverArea(`${name} · ${formatNum(cnt)} ${unit}`);
            canvas.style.cursor = "pointer";
            return;
          }
        }

        self._clearBoundaryHover();
        canvas.style.cursor = "";
      });

      this.map.on("mousedown", (e) => {
        if (self.toolMode === "box") {
          self.drawState = { start: e.lngLat };
          self._clearDrawPreview();
        } else if (self.toolMode === "radius") {
          self.drawState = { start: e.lngLat };
          self._clearDrawPreview();
        } else if (self.toolMode === "polygon" && self.polyPoints.length === 0) {
          self.polyDragging = true;
          self.polyDragStart = e.point;
          self.polyPoints = [[e.lngLat.lng, e.lngLat.lat]];
        }
      });

      this.map.on("mouseup", (e) => {
        if (self.toolMode === "box" && self.drawState) {
          const s = self.drawState.start;
          self.drawState = null;
          self._clearDrawPreview();
          const minLat = Number(Math.min(s.lat, e.lngLat.lat).toFixed(3));
          const maxLat = Number(Math.max(s.lat, e.lngLat.lat).toFixed(3));
          const minLon = Number(Math.min(s.lng, e.lngLat.lng).toFixed(3));
          const maxLon = Number(Math.max(s.lng, e.lngLat.lng).toFixed(3));
          if (Math.abs(maxLat - minLat) < 0.04 && Math.abs(maxLon - minLon) < 0.04) return;
          self.spatialQuery = { type: "bbox", bounds: [minLon, minLat, maxLon, maxLat] };
          self._drawSpatialGraphic();
          self._recomputeSpatialSelection();
          self.setToolMode("pointer");
          showToast(`Selected ${formatNum(self.selectedCount)} in bounding box`);
          self._emit("selection");
          return;
        }

        if (self.toolMode === "radius" && self.drawState) {
          const s = self.drawState.start;
          const km = Math.max(
            10,
            Math.round(haversineKm(s.lat, s.lng, e.lngLat.lat, e.lngLat.lng))
          );
          self.drawState = null;
          self._clearDrawPreview();
          self.spatialQuery = {
            type: "near",
            lat: Number(s.lat.toFixed(4)),
            lon: Number(s.lng.toFixed(4)),
            radiusKm: km,
          };
          self._drawSpatialGraphic();
          self._recomputeSpatialSelection();
          self.setToolMode("pointer");
          showToast(`Selected ${formatNum(self.selectedCount)} within ${km} km`);
          self._emit("selection");
          return;
        }

        if (self.toolMode === "polygon" && self.polyDragging) {
          self.polyDragging = false;
          if (self.polyPoints.length >= 4) {
            self._finishPolygon(self.polyPoints);
          } else {
            self._renderPolygonPreview([e.lngLat.lng, e.lngLat.lat]);
          }
        }
      });

      this.map.on("click", async (e) => {
        if (self.toolMode === "polygon") {
          if (self.polyPoints.length >= 3) {
            const firstPx = self.map.project(self.polyPoints[0]);
            if (Math.hypot(e.point.x - firstPx.x, e.point.y - firstPx.y) <= 14) {
              self._finishPolygon(self.polyPoints);
              return;
            }
          }
          const last = self.polyPoints[self.polyPoints.length - 1];
          const lastPx = last ? self.map.project(last) : null;
          if (!lastPx || Math.hypot(e.point.x - lastPx.x, e.point.y - lastPx.y) > 6) {
            self.polyPoints.push([e.lngLat.lng, e.lngLat.lat]);
          }
          self._renderPolygonPreview([e.lngLat.lng, e.lngLat.lat]);
          return;
        }

        if (self.toolMode !== "pointer") return;

        const stHits = self.map.queryRenderedFeatures(e.point, {
          layers: self._visibleStationLayers(),
        });
        if (stHits.length > 0) {
          const top = stHits[0];
          if (top.properties && top.properties.cluster) {
            const cid = top.properties.cluster_id;
            const src = self.map.getSource("stations-clustered");
            try {
              const zoom = await src.getClusterExpansionZoom(cid);
              self.map.easeTo({
                center: top.geometry.coordinates,
                zoom: Math.min(13, zoom + 0.4),
                duration: 420,
              });
            } catch (_) {}
            return;
          }
          if (top.properties && top.properties.idx != null) {
            const idx = Number(top.properties.idx);
            if (e.originalEvent && e.originalEvent.shiftKey) {
              self.toggleSelectIdx(idx);
              return;
            }
            self._openStationPopup(idx);
            return;
          }
        }

        if (self.popup.isOpen() || self.activeIdx >= 0) {
          self.popup.remove();
          self.activeIdx = -1;
          self._syncSelectedSource();
          self._emit("inspect");
          return;
        }

        if (self.boundaryMode === "basins") {
          const bHits = self.map.queryRenderedFeatures(e.point, { layers: ["basins-fill"] });
          if (bHits.length > 0 && bHits[0].properties && bHits[0].properties.basin) {
            const name = bHits[0].properties.basin;
            if (e.originalEvent && e.originalEvent.shiftKey) {
              self._selectWhere((idx) => self.store.getBasin(idx) === name);
              showToast(`Selected ${formatNum(self.selectedCount)} in ${name}`);
              return;
            }
            const next = self.filters.basin === name ? "" : name;
            self.setFilter("basin", next, Boolean(next));
            return;
          }
        } else if (self.boundaryMode === "states" && self.statesGeo) {
          const sHits = self.map.queryRenderedFeatures(e.point, { layers: ["states-fill"] });
          if (sHits.length > 0 && sHits[0].properties && sHits[0].properties.state) {
            const name = sHits[0].properties.state;
            if (e.originalEvent && e.originalEvent.shiftKey) {
              self._selectWhere((idx) => self.store.getState(idx) === name);
              showToast(`Selected ${formatNum(self.selectedCount)} in ${name}`);
              return;
            }
            const next = self.filters.state === name ? "" : name;
            self.setFilter("state", next, Boolean(next));
            return;
          }
        }
      });

      this.map.on("dblclick", (e) => {
        if (self.toolMode === "polygon" && self.polyPoints.length >= 3) {
          e.preventDefault();
          self._finishPolygon(self.polyPoints);
        }
      });
    }

    getSelectedIndices() {
      const out = [];
      for (let i = 0; i < this.selectedMask.length; i++) {
        if (this.selectedMask[i] === 1) out.push(i);
      }
      return out;
    }

    getExportIndices() {
      if (this.selectedCount > 0) return this.getSelectedIndices();
      return Array.from(this.filteredIndices);
    }

    _dateArgs() {
      if (this.datePreset === "2023") return ["start=2023", "end=2023"];
      if (this.datePreset === "2024-2025") return ["start=2024", "end=2025"];
      if (this.datePreset === "current") return ["start=2026"];
      return ["start=2020", "end=2025"];
    }

    _appendFilterArgs(args, ds) {
      if (this.filters.basin) args.push(`basin=${JSON.stringify(this.filters.basin)}`);
      if (this.filters.state) args.push(`state=${JSON.stringify(this.filters.state)}`);
      if (
        (ds.id === "groundwater" || ds.id === "discharge" || ds.id === "swq" || ds.id === "gwq") &&
        this.filters.agency
      ) {
        args.push(`agency=${JSON.stringify(this.filters.agency)}`);
      }
      if ((ds.id === "groundwater" || ds.id === "discharge") && this.filters.category) {
        args.push(`mode=${JSON.stringify(this.filters.category.toLowerCase())}`);
      }
    }

    _closedPolygonRing() {
      if (!this.spatialQuery || this.spatialQuery.type !== "polygon") return [];
      const raw = this.spatialQuery.ring || [];
      if (!raw.length) return [];
      const ring = raw.map((pt) => [Number(pt[0].toFixed(4)), Number(pt[1].toFixed(4))]);
      const first = ring[0];
      const last = ring[ring.length - 1];
      if (first[0] !== last[0] || first[1] !== last[1]) {
        ring.push([first[0], first[1]]);
      }
      return ring;
    }

    isLargePolygon() {
      return this._closedPolygonRing().length > 20;
    }

    generatePython() {
      const ds = this.dataset;
      if (!ds) return "";
      const fn = ds.python_fn;
      const dateArgs = this._dateArgs();
      const lines = ["import wrislib as wris"];
      const args = [];
      const selIdx = this.getSelectedIndices();

      if (this.spatialQuery && this.spatialQuery.type === "bbox") {
        const [a, b, c, d] = this.spatialQuery.bounds;
        args.push(`bbox=(${a.toFixed(3)}, ${b.toFixed(3)}, ${c.toFixed(3)}, ${d.toFixed(3)})`);
        this._appendFilterArgs(args, ds);
      } else if (this.spatialQuery && this.spatialQuery.type === "near") {
        const q = this.spatialQuery;
        args.push(`near=(${q.lat.toFixed(4)}, ${q.lon.toFixed(4)}, ${q.radiusKm})`);
        this._appendFilterArgs(args, ds);
      } else if (this.spatialQuery && this.spatialQuery.type === "polygon") {
        const ring = this._closedPolygonRing();
        if (ring.length > 20) {
          args.push('geometry="wris_polygon.geojson"');
        } else {
          lines.unshift("from shapely.geometry import Polygon");
          lines.push("");
          const tuples = ring.map((pt) => `(${pt[0].toFixed(4)}, ${pt[1].toFixed(4)})`);
          lines.push("poly = Polygon([");
          for (let i = 0; i < tuples.length; i += 3) {
            lines.push("    " + tuples.slice(i, i + 3).join(", ") + ",");
          }
          lines.push("])");
          args.push("geometry=poly");
        }
        this._appendFilterArgs(args, ds);
      } else if (selIdx.length > 25) {
        const fname = `wris_${ds.id}_${selIdx.length}.csv`;
        lines.unshift("import pandas as pd");
        lines.push("");
        lines.push(
          `stations = pd.read_csv(${JSON.stringify(fname)}, dtype={"id": str})["id"].tolist()`
        );
        if (ds.id_kwarg) {
          args.push(`${ds.id_kwarg}=stations`);
        } else {
          args.push("stations");
        }
      } else if (selIdx.length > 0) {
        const ids = selIdx.map((idx) => this.store.getCode(idx));
        const idExpr =
          ids.length === 1
            ? JSON.stringify(ids[0])
            : "[" + ids.map((x) => JSON.stringify(x)).join(", ") + "]";
        if (ds.id_kwarg) {
          args.push(`${ds.id_kwarg}=${idExpr}`);
        } else {
          args.push(idExpr);
        }
      } else {
        this._appendFilterArgs(args, ds);
        if (args.length === 0) {
          args.push(
            ds.id === "groundwater"
              ? 'state="Maharashtra"'
              : ds.id === "gwq"
                ? 'state="Rajasthan"'
                : 'basin="Krishna"'
          );
        }
      }

      if (lines.length === 1) lines.push("");
      if (ds.id === "swq" || ds.id === "gwq") {
        appendWqParametersArg(args, this.filters, this.store, selIdx, ds.id);
      }
      dateArgs.forEach((a) => args.push(a));

      const single = `df = ${fn}(${args.join(", ")})`;
      if (single.length <= 68) {
        lines.push(single);
      } else {
        lines.push(`df = ${fn}(`);
        args.forEach((arg) => lines.push(`    ${arg},`));
        lines.push(")");
      }
      return lines.join("\n");
    }

    async copyIds() {
      const list = this.getExportIndices();
      if (!list.length) {
        showToast("No stations to copy");
        return;
      }
      await copyText(list.map((idx) => this.store.getCode(idx)).join(", "));
      showToast(`Copied ${formatNum(list.length)} ID${list.length === 1 ? "" : "s"}`);
    }

    async copySingleId(id) {
      await copyText(id);
      showToast(`Copied ${id}`);
    }

    async copyPython() {
      await copyText(this.generatePython());
      showToast("Copied wrislib Python snippet");
    }

    downloadCsv() {
      const list = this.getExportIndices();
      if (!list.length) {
        showToast("No stations to export");
        return;
      }
      const first = this.store.getRecord(list[0]);
      const cols = Object.keys(first);
      const rows = [cols.map(csvCell).join(",")];
      for (let i = 0; i < list.length; i++) {
        const rec = this.store.getRecord(list[i]);
        rows.push(cols.map((c) => csvCell(rec[c])).join(","));
      }
      const fname = `wris_${this.dataset.id}_${list.length}.csv`;
      triggerDownload(fname, rows.join("\n"), "text/csv;charset=utf-8");
      showToast(`Downloaded ${fname}`);
    }

    downloadPolygonGeoJson() {
      const ring = this._closedPolygonRing();
      if (ring.length < 4) {
        showToast("No polygon to export");
        return;
      }
      const fc = {
        type: "FeatureCollection",
        features: [
          {
            type: "Feature",
            properties: {},
            geometry: { type: "Polygon", coordinates: [ring] },
          },
        ],
      };
      const fname = "wris_polygon.geojson";
      triggerDownload(fname, JSON.stringify(fc, null, 2), "application/geo+json");
      showToast(`Downloaded ${fname}`);
    }

    downloadGeoJson() {
      const list = this.getExportIndices();
      if (!list.length) {
        showToast("No stations to export");
        return;
      }
      const features = list.map((idx) => {
        const rec = this.store.getRecord(idx);
        const props = { ...rec };
        delete props.lat;
        delete props.lon;
        return {
          type: "Feature",
          properties: props,
          geometry: { type: "Point", coordinates: [rec.lon, rec.lat] },
        };
      });
      const fname = `wris_${this.dataset.id}_${list.length}.geojson`;
      triggerDownload(
        fname,
        JSON.stringify({ type: "FeatureCollection", features }, null, 2),
        "application/geo+json"
      );
      showToast(`Downloaded ${fname}`);
    }

    renderPopupHtml(idx) {
      const rec = this.store.getRecord(idx);
      const isSelected = this.selectedMask[idx] === 1;
      const ds = this.dataset;
      let badgeHtml = "";
      if (ds.categoryField) {
        const col = this.colorForIdx(idx);
        const lbl = escapeHtml(this.categoryLabelForIdx(idx));
        badgeHtml = `<span class="badge" style="background:${col}18;color:${col}"><span class="dot" style="background:${col}"></span>${lbl}</span>`;
      } else if (rec.reservoir_id) {
        badgeHtml = `<span class="badge" style="background:var(--accent-soft);color:var(--accent)">Also in Reservoir Storage</span>`;
      }
      const items = [];
      for (let i = 0; i < ds.detail_fields.length; i++) {
        const f = ds.detail_fields[i];
        const raw = rec[f.key];
        if (raw === null || raw === undefined || raw === "") continue;
        const val = escapeHtml(raw) + (f.suffix || "");
        items.push(
          `<div class="meta-item"><div class="meta-label">${escapeHtml(f.label)}</div><div class="meta-value" title="${val}">${val}</div></div>`
        );
      }
      items.push(
        `<div class="meta-item"><div class="meta-label">Coordinates</div><div class="meta-value mono">${Number(rec.lat).toFixed(3)}, ${Number(rec.lon).toFixed(3)}</div></div>`
      );
      const paramsHtml =
        ds.id === "swq" || ds.id === "gwq"
          ? renderSwqMeasuredParamsHtml(rec.parameters, escapeHtml)
          : "";
      return `
        <div class="popup-card">
          <div class="popup-title">${escapeHtml(rec.name)}</div>
          <div class="popup-sub">
            <span class="id-pill">${escapeHtml(rec.id)}</span>
            ${badgeHtml}
          </div>
          <div class="meta-grid">${items.join("")}</div>
          ${paramsHtml}
          <div class="popup-actions">
            <button class="btn btn-sm" data-act="copy-id" data-id="${escapeHtml(rec.id)}">Copy ID</button>
            <button class="btn btn-sm ${isSelected ? "btn-primary" : "btn-soft"}" data-act="toggle-sel" data-idx="${idx}">${isSelected ? "Selected ✓" : "+ Select"}</button>
          </div>
        </div>
      `;
    }

    renderLegendHtml() {
      const ds = this.dataset;
      if (!ds) return "";
      if (!ds.categoryField || !ds.categories.length) {
        return `<span class="legend-item"><span class="dot" style="background:${ds.accent}"></span>${escapeHtml(ds.label)}</span>`;
      }
      return ds.categories
        .map(
          (c) =>
            `<span class="legend-item"><span class="dot" style="background:${c.color}"></span>${escapeHtml(c.label)}</span>`
        )
        .join("");
    }

    _emit(reason) {
      this.onChange(reason, this);
    }
  }

  function renderDatasetOptionsHtml(datasets, activeId) {
    if (!Array.isArray(datasets)) return "";
    return datasets
      .map((d) => {
        const isActive = Boolean(activeId && d.id === activeId);
        const accent = escapeHtml(d.accent || "#0284c7");
        const countStr = formatNum(d.count);
        return (
          `<button type="button" class="dataset-option${isActive ? " active" : ""}" ` +
          `role="option" id="ds-opt-${escapeHtml(d.id)}" data-ds="${escapeHtml(d.id)}" ` +
          `aria-selected="${isActive ? "true" : "false"}" tabindex="-1">` +
          `<span class="dot" style="background:${accent}"></span>` +
          `<span class="dataset-opt-label">${escapeHtml(d.label)}</span>` +
          `<span class="dataset-opt-count mono">${escapeHtml(countStr)}</span>` +
          `<span class="dataset-opt-check" aria-hidden="true">` +
          `<svg viewBox="0 0 16 16"><path d="M3.5 8.5L6.5 11.5L12.5 4.8" /></svg>` +
          `</span>` +
          `</button>`
        );
      })
      .join("");
  }

  async function mountExplorerApp() {
    const mapEl = document.getElementById("map");
    if (!mapEl) return;

    let datasetMenuOpen = false;
    let datasetFocusedIdx = -1;
    let filtersOpen = false;
    let codeOpen = false;
    let searchTimer = null;

    const stageEl = document.querySelector(".stage");
    const hoverTip = document.getElementById("hover-tooltip");
    const areaReadout = document.getElementById("area-readout");
    const btnDatasetPicker = document.getElementById("btn-dataset-picker");
    const datasetPickerDot = document.getElementById("dataset-picker-dot");
    const datasetPickerLabel = document.getElementById("dataset-picker-label");
    const datasetPopover = document.getElementById("dataset-popover");
    const datasetListbox = document.getElementById("dataset-listbox");
    const filterPop = document.getElementById("filter-popover");
    const codePop = document.getElementById("code-popover");
    const dock = document.getElementById("selection-dock");
    const loadingPill = document.getElementById("loading-pill");
    const loadingText = document.getElementById("loading-text");

    const TOOL_HINTS = {
      box: "Drag a rectangle to select · Esc to cancel",
      radius: "Click center and drag outward · Esc to cancel",
      polygon: "Click vertices (double-click to close) or drag custom shape · Esc to cancel",
    };

    const engine = new ExplorerEngine({
      mapEl,
      onLoading: (busy, msg) => {
        loadingPill.classList.toggle("show", busy);
        if (msg) loadingText.textContent = msg;
      },
      onHoverStation: (text, pt) => {
        if (!text || !pt) {
          hoverTip.style.display = "none";
          return;
        }
        hoverTip.textContent = text;
        hoverTip.style.left = pt.x + "px";
        hoverTip.style.top = pt.y + "px";
        hoverTip.style.display = "block";
      },
      onHoverArea: (text) => {
        if (!text) {
          areaReadout.classList.remove("show");
          return;
        }
        areaReadout.textContent = text;
        areaReadout.classList.add("show");
      },
      onChange: (reason) => {
        if (reason === "dataset") {
          codeOpen = false;
          populateFilterControls();
        }
        renderAll();
      },
    });

    mapEl.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-act]");
      if (!btn) return;
      const act = btn.dataset.act;
      if (act === "copy-id") engine.copySingleId(btn.dataset.id);
      if (act === "toggle-sel") engine.toggleSelectIdx(Number(btn.dataset.idx));
    });

    function getDatasetOptions() {
      return datasetListbox ? Array.from(datasetListbox.querySelectorAll(".dataset-option")) : [];
    }

    function setDatasetFocusIndex(idx, moveDomFocus) {
      const opts = getDatasetOptions();
      if (!opts.length) {
        datasetFocusedIdx = -1;
        return;
      }
      const next = ((idx % opts.length) + opts.length) % opts.length;
      datasetFocusedIdx = next;
      opts.forEach((opt, i) => {
        const isFocused = i === next;
        opt.classList.toggle("focused", isFocused);
        opt.setAttribute("tabindex", isFocused ? "0" : "-1");
      });
      if (datasetListbox) {
        datasetListbox.setAttribute("aria-activedescendant", opts[next].id);
      }
      if (typeof opts[next].scrollIntoView === "function") {
        opts[next].scrollIntoView({ block: "nearest" });
      }
      if (moveDomFocus && typeof opts[next].focus === "function") {
        opts[next].focus();
      }
    }

    function openDatasetMenu(preferredIdx, moveDomFocus) {
      if (!engine.manifest || !engine.manifest.datasets.length) return;
      datasetMenuOpen = true;
      filtersOpen = false;
      codeOpen = false;
      renderAll();
      const activeIdx = engine.manifest.datasets.findIndex(
        (d) => engine.dataset && d.id === engine.dataset.id
      );
      const startIdx =
        typeof preferredIdx === "number" && preferredIdx >= 0
          ? preferredIdx
          : activeIdx >= 0
            ? activeIdx
            : 0;
      setDatasetFocusIndex(startIdx, moveDomFocus !== false);
    }

    function resetDatasetMenuState() {
      if (
        datasetPopover &&
        document.activeElement &&
        typeof datasetPopover.contains === "function" &&
        datasetPopover.contains(document.activeElement) &&
        typeof document.activeElement.blur === "function"
      ) {
        document.activeElement.blur();
      }
      datasetMenuOpen = false;
      datasetFocusedIdx = -1;
      getDatasetOptions().forEach((opt) => {
        opt.classList.remove("focused");
        opt.setAttribute("tabindex", "-1");
      });
      if (datasetListbox) {
        datasetListbox.removeAttribute("aria-activedescendant");
      }
    }

    function closeDatasetMenu(restoreFocus) {
      if (!datasetMenuOpen) return;
      if (restoreFocus && btnDatasetPicker && typeof btnDatasetPicker.focus === "function") {
        btnDatasetPicker.focus();
      }
      resetDatasetMenuState();
      renderAll();
    }

    function selectDatasetFromMenu(datasetId, restoreFocus) {
      closeDatasetMenu(restoreFocus);
      if (!datasetId) return;
      if (engine.dataset && engine.dataset.id === datasetId) {
        engine.cancelPendingDataset();
        return;
      }
      engine.setDataset(datasetId);
    }

    function populateDatasetMenu() {
      if (!datasetListbox || !engine.manifest) return;
      const activeId = engine.dataset ? engine.dataset.id : null;
      datasetListbox.innerHTML = renderDatasetOptionsHtml(engine.manifest.datasets, activeId);
      getDatasetOptions().forEach((opt, idx) => {
        opt.addEventListener("click", () => {
          selectDatasetFromMenu(opt.dataset.ds, false);
        });
        opt.addEventListener("mouseenter", () => {
          if (datasetMenuOpen) setDatasetFocusIndex(idx, false);
        });
      });
    }

    function populateFilterControls() {
      const store = engine.store;
      const ds = engine.dataset;
      if (!store || !ds) return;
      document.getElementById("filter-basin").innerHTML =
        '<option value="">All Basins</option>' +
        store.basins.map((b) => `<option value="${escapeHtml(b)}">${escapeHtml(b)}</option>`).join("");
      document.getElementById("filter-state").innerHTML =
        '<option value="">All States / UTs</option>' +
        store.states.map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join("");
      const agencyRow = document.getElementById("row-agency");
      if (agencyRow) {
        if (store.agencies && store.agencies.length) {
          agencyRow.style.display = "flex";
          document.getElementById("filter-agency").innerHTML =
            '<option value="">All Agencies</option>' +
            store.agencies
              .map((a) => `<option value="${escapeHtml(a)}">${escapeHtml(a)}</option>`)
              .join("");
        } else {
          agencyRow.style.display = "none";
        }
      }
      const paramRow = document.getElementById("row-parameter");
      if (paramRow) {
        if (ds.has_parameter_filter && store.parameters && store.parameters.length) {
          paramRow.style.display = "flex";
          document.getElementById("filter-parameter").innerHTML =
            '<option value="">All Parameters</option>' +
            store.parameters
              .map((p) => `<option value="${escapeHtml(p.value)}">${escapeHtml(p.label)}</option>`)
              .join("");
        } else {
          paramRow.style.display = "none";
        }
      }
      const catRow = document.getElementById("row-category");
      if (ds.categoryField && ds.categories.length) {
        catRow.style.display = "flex";
        document.getElementById("label-category").textContent = ds.categoryLabel || "Category";
        document.getElementById("filter-category").innerHTML =
          `<option value="">All ${escapeHtml(ds.categoryLabel || "Categories")}</option>` +
          ds.categories
            .map((c) => `<option value="${escapeHtml(String(c.value))}">${escapeHtml(c.label)}</option>`)
            .join("");
      } else {
        catRow.style.display = "none";
      }
      document.getElementById("filter-search").value = "";
    }

    function renderAll() {
      if (datasetPickerDot) {
        datasetPickerDot.style.background = engine.dataset
          ? engine.dataset.accent || "var(--accent)"
          : "var(--muted)";
      }
      if (datasetPickerLabel) {
        datasetPickerLabel.textContent = engine.dataset ? engine.dataset.label : "Select dataset";
      }
      if (btnDatasetPicker) {
        btnDatasetPicker.classList.toggle("open", datasetMenuOpen);
        btnDatasetPicker.setAttribute("aria-expanded", datasetMenuOpen ? "true" : "false");
        btnDatasetPicker.setAttribute(
          "title",
          engine.dataset ? `Dataset: ${engine.dataset.label}` : "Select dataset"
        );
      }
      if (datasetPopover) {
        datasetPopover.classList.toggle("open", datasetMenuOpen);
        datasetPopover.setAttribute("aria-hidden", datasetMenuOpen ? "false" : "true");
      }
      getDatasetOptions().forEach((opt) => {
        const isActive = Boolean(engine.dataset && opt.dataset.ds === engine.dataset.id);
        opt.classList.toggle("active", isActive);
        opt.setAttribute("aria-selected", isActive ? "true" : "false");
      });
      if (!engine.dataset) return;
      document.querySelectorAll("#boundary-tabs button").forEach((b) => {
        b.classList.toggle("active", b.dataset.bmode === engine.boundaryMode);
      });
      document.querySelectorAll("#view-mode-tabs button").forEach((b) => {
        b.classList.toggle("active", b.dataset.vmode === engine.viewMode);
      });
      const dense = engine.isDense();
      document.getElementById("view-mode-wrap").style.display = dense ? "inline-flex" : "none";
      if (stageEl) {
        stageEl.classList.toggle("has-view-mode", dense);
      }

      document.querySelectorAll(".tool-btn[data-tool]").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.tool === engine.toolMode);
      });

      const hintEl = document.getElementById("tool-hint");
      const hintText = TOOL_HINTS[engine.toolMode] || "";
      hintEl.textContent = hintText;
      hintEl.classList.toggle("show", Boolean(hintText));

      document.getElementById("filter-basin").value = engine.filters.basin;
      document.getElementById("filter-state").value = engine.filters.state;
      const agencySel = document.getElementById("filter-agency");
      if (agencySel) agencySel.value = engine.filters.agency;
      const paramSel = document.getElementById("filter-parameter");
      if (paramSel) paramSel.value = engine.filters.parameter;
      const catSel = document.getElementById("filter-category");
      if (catSel) catSel.value = engine.filters.category;

      const filterCnt = [
        engine.filters.basin,
        engine.filters.state,
        engine.filters.agency,
        engine.filters.parameter,
        engine.filters.category,
      ].filter(Boolean).length;
      const btnFilters = document.getElementById("btn-filters");
      btnFilters.textContent = filterCnt ? `Filters · ${filterCnt}` : "Filters";
      btnFilters.classList.toggle("btn-active", filtersOpen || filterCnt > 0);
      btnFilters.setAttribute("aria-expanded", filtersOpen ? "true" : "false");
      filterPop.classList.toggle("open", filtersOpen);

      const areaParts = [];
      if (engine.filters.basin) areaParts.push(engine.filters.basin);
      if (engine.filters.state) areaParts.push(engine.filters.state);
      const areaChip = document.getElementById("area-chip");
      areaChip.classList.toggle("show", areaParts.length > 0);
      if (areaParts.length > 0) {
        document.getElementById("area-chip-text").textContent = areaParts.join(" · ");
      }

      const visible = engine.filteredIndices.length;
      const unit = visible === 1 ? engine.dataset.unit_singular : engine.dataset.unit_plural;
      document.getElementById("live-count").textContent = `${formatNum(visible)} ${unit}`;
      document.getElementById("legend-items").innerHTML = engine.renderLegendHtml();

      const selCount = engine.selectedCount;
      const hasSel = selCount > 0 || Boolean(engine.spatialQuery);
      dock.classList.toggle("open", hasSel);
      if (!hasSel) codeOpen = false;

      if (hasSel) {
        let label = `${formatNum(selCount)} selected`;
        if (engine.spatialQuery && engine.spatialQuery.type === "bbox") {
          label = `bbox · ${formatNum(selCount)} selected`;
        } else if (engine.spatialQuery && engine.spatialQuery.type === "near") {
          label = `${engine.spatialQuery.radiusKm} km · ${formatNum(selCount)} selected`;
        } else if (engine.spatialQuery && engine.spatialQuery.type === "polygon") {
          label = `polygon · ${formatNum(selCount)} selected`;
        }
        document.getElementById("sel-count").innerHTML = `<span class="dot" style="background:${engine.dataset.accent || "var(--water)"}"></span>${label}`;
        const isNear = Boolean(engine.spatialQuery && engine.spatialQuery.type === "near");
        document.getElementById("near-adjust").classList.toggle("show", isNear);
        if (isNear) {
          document.getElementById("near-slider").value = engine.spatialQuery.radiusKm;
          document.getElementById("near-val").textContent = engine.spatialQuery.radiusKm + " km";
        }
        document.getElementById("code-pre").textContent = engine.generatePython();
        const isLargePoly =
          Boolean(engine.spatialQuery && engine.spatialQuery.type === "polygon") &&
          engine.isLargePolygon();
        const showCsvNote = selCount > 25 && !engine.spatialQuery;
        const noteEl = document.getElementById("code-pop-note");
        const noteTextEl = document.getElementById("code-pop-note-text");
        const noteBtnEl = document.getElementById("btn-note-csv");
        if (isLargePoly) {
          noteTextEl.textContent = "Polygon has >20 vertices — export GeoJSON so the code stays clean.";
          noteBtnEl.textContent = "Download Polygon";
          noteEl.classList.add("show");
        } else if (showCsvNote) {
          noteTextEl.textContent = "Large selection uses your exported station CSV so the code stays clean.";
          noteBtnEl.textContent = "Download CSV";
          noteEl.classList.add("show");
        } else {
          noteEl.classList.remove("show");
        }
      }

      document.querySelectorAll("#date-presets button").forEach((b) => {
        b.classList.toggle("active", b.dataset.preset === engine.datePreset);
      });
      codePop.classList.toggle("open", codeOpen && hasSel);
      document.getElementById("btn-python").classList.toggle("btn-active", codeOpen && hasSel);
    }

    if (btnDatasetPicker) {
      btnDatasetPicker.addEventListener("click", (e) => {
        if (datasetMenuOpen) {
          closeDatasetMenu(false);
        } else {
          openDatasetMenu(-1, e.detail === 0);
        }
      });
      btnDatasetPicker.addEventListener("keydown", (e) => {
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          const opts = getDatasetOptions();
          if (!opts.length) return;
          const activeIdx = engine.manifest
            ? engine.manifest.datasets.findIndex((d) => engine.dataset && d.id === engine.dataset.id)
            : 0;
          const baseIdx = activeIdx >= 0 ? activeIdx : 0;
          if (!datasetMenuOpen) {
            openDatasetMenu(baseIdx, true);
          } else {
            const delta = e.key === "ArrowDown" ? 1 : -1;
            setDatasetFocusIndex((datasetFocusedIdx >= 0 ? datasetFocusedIdx : baseIdx) + delta, true);
          }
        } else if (e.key === "Escape" && datasetMenuOpen) {
          e.preventDefault();
          if (typeof e.stopPropagation === "function") e.stopPropagation();
          closeDatasetMenu(true);
        } else if (e.key === "Tab" && datasetMenuOpen) {
          closeDatasetMenu(false);
        }
      });
    }

    if (datasetListbox) {
      datasetListbox.addEventListener("keydown", (e) => {
        if (!datasetMenuOpen) return;
        const opts = getDatasetOptions();
        if (!opts.length) return;
        if (e.key === "ArrowDown") {
          e.preventDefault();
          setDatasetFocusIndex((datasetFocusedIdx >= 0 ? datasetFocusedIdx : -1) + 1, true);
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          setDatasetFocusIndex((datasetFocusedIdx >= 0 ? datasetFocusedIdx : 0) - 1, true);
        } else if (e.key === "Home") {
          e.preventDefault();
          setDatasetFocusIndex(0, true);
        } else if (e.key === "End") {
          e.preventDefault();
          setDatasetFocusIndex(opts.length - 1, true);
        } else if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          const target = opts[datasetFocusedIdx >= 0 ? datasetFocusedIdx : 0];
          if (target) {
            selectDatasetFromMenu(target.dataset.ds, true);
          }
        } else if (e.key === "Escape") {
          e.preventDefault();
          if (typeof e.stopPropagation === "function") e.stopPropagation();
          closeDatasetMenu(true);
        } else if (e.key === "Tab") {
          closeDatasetMenu(true);
        }
      });
    }

    document.addEventListener("click", (e) => {
      if (!datasetMenuOpen) return;
      const target = e.target;
      if (
        (btnDatasetPicker && btnDatasetPicker.contains(target)) ||
        (datasetPopover && datasetPopover.contains(target))
      ) {
        return;
      }
      closeDatasetMenu(false);
    });

    document.querySelectorAll("#boundary-tabs button").forEach((btn) => {
      btn.addEventListener("click", () => engine.setBoundaryMode(btn.dataset.bmode));
    });
    document.querySelectorAll("#view-mode-tabs button").forEach((btn) => {
      btn.addEventListener("click", () => engine.setViewMode(btn.dataset.vmode));
    });
    document.querySelectorAll(".tool-btn[data-tool]").forEach((btn) => {
      btn.addEventListener("click", () => {
        filtersOpen = false;
        if (datasetMenuOpen) resetDatasetMenuState();
        const next = btn.dataset.tool;
        engine.setToolMode(engine.toolMode === next && next !== "pointer" ? "pointer" : next);
      });
    });
    document.getElementById("btn-home").addEventListener("click", () => engine.resetView());
    document.getElementById("btn-theme").addEventListener("click", () => engine.toggleTheme());

    document.getElementById("btn-filters").addEventListener("click", () => {
      filtersOpen = !filtersOpen;
      if (filtersOpen && datasetMenuOpen) resetDatasetMenuState();
      renderAll();
    });
    document.getElementById("btn-close-filters").addEventListener("click", () => {
      filtersOpen = false;
      renderAll();
    });
    document.getElementById("filter-basin").addEventListener("change", (e) => {
      engine.setFilter("basin", e.target.value, Boolean(e.target.value));
    });
    document.getElementById("filter-state").addEventListener("change", (e) => {
      engine.setFilter("state", e.target.value, Boolean(e.target.value));
    });
    const agencySelect = document.getElementById("filter-agency");
    if (agencySelect) {
      agencySelect.addEventListener("change", (e) => {
        engine.setFilter("agency", e.target.value, false);
      });
    }
    const paramSelect = document.getElementById("filter-parameter");
    if (paramSelect) {
      paramSelect.addEventListener("change", (e) => {
        engine.setFilter("parameter", e.target.value, false);
      });
    }
    document.getElementById("filter-category").addEventListener("change", (e) => {
      engine.setFilter("category", e.target.value, false);
    });
    document.getElementById("filter-search").addEventListener("input", (e) => {
      const val = e.target.value;
      clearTimeout(searchTimer);
      const delay = engine.isDense() ? 250 : 120;
      searchTimer = setTimeout(() => engine.setFilter("search", val, false), delay);
    });
    document.getElementById("btn-clear-filters").addEventListener("click", () => {
      document.getElementById("filter-search").value = "";
      engine.clearFilters(true);
    });
    document.getElementById("btn-all-india").addEventListener("click", () => {
      document.getElementById("filter-search").value = "";
      engine.clearFilters(true);
    });

    document.getElementById("near-slider").addEventListener("input", (e) => {
      engine.setRadiusKm(e.target.value);
    });
    document.getElementById("btn-copy-ids").addEventListener("click", () => engine.copyIds());
    document.getElementById("btn-python").addEventListener("click", () => {
      codeOpen = !codeOpen;
      if (codeOpen && datasetMenuOpen) resetDatasetMenuState();
      renderAll();
    });
    document.getElementById("btn-pop-copy").addEventListener("click", () => engine.copyPython());
    document.getElementById("btn-pop-close").addEventListener("click", () => {
      codeOpen = false;
      renderAll();
    });
    document.querySelectorAll("#date-presets button").forEach((btn) => {
      btn.addEventListener("click", () => engine.setDatePreset(btn.dataset.preset));
    });
    document.getElementById("btn-csv").addEventListener("click", () => engine.downloadCsv());
    document.getElementById("btn-note-csv").addEventListener("click", () => {
      if (engine.spatialQuery && engine.spatialQuery.type === "polygon" && engine.isLargePolygon()) {
        engine.downloadPolygonGeoJson();
      } else {
        engine.downloadCsv();
      }
    });
    document.getElementById("btn-geo").addEventListener("click", () => engine.downloadGeoJson());
    document.getElementById("btn-clear-sel").addEventListener("click", () => engine.clearSelection());

    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      if (datasetMenuOpen) {
        closeDatasetMenu(true);
        return;
      }
      if (engine.toolMode !== "pointer") {
        engine.setToolMode("pointer");
        return;
      }
      if (filtersOpen || codeOpen) {
        filtersOpen = false;
        codeOpen = false;
        renderAll();
        return;
      }
      if (engine.selectedCount > 0 || engine.spatialQuery || engine.activeIdx >= 0) {
        engine.clearSelection();
      }
    });

    await engine.init();
    populateDatasetMenu();
    populateFilterControls();
    renderAll();
    requestAnimationFrame(() => {
      document.body.classList.remove("booting");
    });
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", () => {
        mountExplorerApp();
      });
    } else {
      mountExplorerApp();
    }
  }

  return {
    ExplorerEngine,
    buildDatasetStore,
    renderDatasetOptionsHtml,
    appendWqParametersArg,
    getRequestedDatasetId,
    escapeHtml,
    formatNum,
    showToast,
    getTheme,
    detectParentTheme,
    mountExplorerApp,
  };
})();
