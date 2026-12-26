// src/recoveryChecksum.ts
var e = /* @__PURE__ */ new Uint32Array(2048);
for (let t = 0; t < 256; t++) {
	let n = t;
	for (let e = 0; e < 8; e++) n = n >>> 1 ^ (n & 1 ? 0xedb88320 : 0);
	e[t] = n;
}
for (let t = 256; t < e.length; t++) {
	let n = e[t - 256];
	e[t] = n >>> 8 ^ e[n & 255];
}
function t(t) {
	let n = 0xffffffff, r = 0;
	for (; r + 3 < t.length; r += 4) {
		let i = n ^ t.charCodeAt(r) ^ t.charCodeAt(r + 1) << 16, a = t.charCodeAt(r + 2), o = t.charCodeAt(r + 3);
		n = e[1792 + (i & 255)] ^ e[1536 + (i >>> 8 & 255)] ^ e[1280 + (i >>> 16 & 255)] ^ e[1024 + (i >>> 24)] ^ e[768 + (a & 255)] ^ e[512 + (a >>> 8)] ^ e[256 + (o & 255)] ^ e[o >>> 8];
	}
	for (; r < t.length; r++) {
		let i = t.charCodeAt(r);
		n = n >>> 8 ^ e[(n ^ i) & 255], n = n >>> 8 ^ e[(n ^ i >>> 8) & 255];
	}
	return ~n >>> 0;
}
// src/randomId.ts
function n() {
	return crypto.getRandomValues(/* @__PURE__ */ new Uint32Array(4)).join("-");
}
// ../../node_modules/.pnpm/idb@8.0.4/node_modules/idb/build/index.js
var r = (e, t) => t.some((t) => e instanceof t), i, a;
function o() {
	return i ||= [
		IDBIndex,
		IDBObjectStore,
		IDBCursor,
		IDBDatabase,
		IDBTransaction
	];
}
function s() {
	return a ||= [
		"advance",
		"continue",
		"continuePrimaryKey"
	].map((e) => IDBCursor.prototype[e]);
}
var c = /* @__PURE__ */ new WeakMap(), l = /* @__PURE__ */ new WeakMap(), u = /* @__PURE__ */ new WeakMap();
function d(e) {
	let t = new Promise((t, n) => {
		let r = () => {
			e.removeEventListener("success", i), e.removeEventListener("error", a);
		}, i = () => {
			t(_(e.result)), r();
		}, a = () => {
			n(e.error), r();
		};
		e.addEventListener("success", i), e.addEventListener("error", a);
	});
	return u.set(t, e), t;
}
function f(e) {
	if (c.has(e)) return;
	let t = new Promise((t, n) => {
		let r = () => {
			e.removeEventListener("complete", i), e.removeEventListener("error", a), e.removeEventListener("abort", a);
		}, i = () => {
			t(), r();
		}, a = () => {
			n(e.error || new DOMException("AbortError", "AbortError")), r();
		};
		e.addEventListener("complete", i), e.addEventListener("error", a), e.addEventListener("abort", a);
	});
	c.set(e, t);
}
var p = {
	get(e, t, n) {
		if (e instanceof IDBTransaction) {
			if (t === "done") return c.get(e);
			if (t === "store") return n.objectStoreNames[1] ? void 0 : n.objectStore(n.objectStoreNames[0]);
		}
		return _(e[t]);
	},
	set(e, t, n) {
		return e[t] = n, !0;
	},
	has(e, t) {
		return e instanceof IDBTransaction && (t === "done" || t === "store") || t in e;
	}
};
function m(e) {
	p = e(p);
}
function h(e) {
	return s().includes(e) ? function(...t) {
		return e.apply(v(this), t), _(this.request);
	} : function(...t) {
		return _(e.apply(v(this), t));
	};
}
function g(e) {
	return typeof e == "function" ? h(e) : (e instanceof IDBTransaction && f(e), r(e, o()) ? new Proxy(e, p) : e);
}
function _(e) {
	if (e instanceof IDBRequest) return d(e);
	if (l.has(e)) return l.get(e);
	let t = g(e);
	return Object.is(t, e) || (l.set(e, t), u.set(t, e)), t;
}
var v = (e) => u.get(e);
function y(e, t, { blocked: n, upgrade: r, blocking: i, terminated: a } = {}) {
	let o = indexedDB.open(e, t), s = _(o);
	return r && o.addEventListener("upgradeneeded", (e) => {
		r(_(o.result), e.oldVersion, e.newVersion, _(o.transaction), e);
	}), n && o.addEventListener("blocked", (e) => n(e.oldVersion, e.newVersion, e)), s.then((e) => {
		a && e.addEventListener("close", () => a()), i && e.addEventListener("versionchange", (e) => i(e.oldVersion, e.newVersion, e));
	}).catch(() => {}), s;
}
var b = [
	"get",
	"getKey",
	"getAll",
	"getAllKeys",
	"count"
], x = [
	"put",
	"add",
	"delete",
	"clear"
], S = {};
function C(e, t) {
	if (!(e instanceof IDBDatabase && !(t in e) && typeof t == "string")) return;
	if (S[t]) return S[t];
	let n = t.replace(/FromIndex$/, ""), r = t !== n, i = x.includes(n);
	return !(n in (r ? IDBIndex : IDBObjectStore).prototype) || !(i || b.includes(n)) ? void 0 : S[t] = async function(e, ...t) {
		let a = this.transaction(e, i ? "readwrite" : "readonly"), o = a.store;
		return r && (o = o.index(t.shift())), (await Promise.all([o[n](...t), i && a.done]))[0];
	};
}
m((e) => ({
	...e,
	get: (t, n, r) => C(t, n) || e.get(t, n, r),
	has: (t, n) => !!C(t, n) || e.has(t, n)
}));
var w = [
	"advance",
	"continue",
	"continuePrimaryKey"
], T = {}, E = /* @__PURE__ */ new WeakMap(), D = /* @__PURE__ */ new WeakMap(), O = { get(e, t) {
	if (!w.includes(t)) return e[t];
	let n = T[t];
	return n ||= T[t] = function(...e) {
		E.set(this, D.get(this)[t](...e));
	};
} };
async function* k(...e) {
	let t = this;
	if (t instanceof IDBCursor || (t = await t.openCursor(...e)), !t) return;
	t = t;
	let n = new Proxy(t, O);
	for (D.set(n, t), u.set(n, v(t)); t;) yield n, t = await (E.get(n) || t.continue()), E.delete(n);
}
function A(e, t) {
	return t === Symbol.asyncIterator && r(e, [
		IDBIndex,
		IDBObjectStore,
		IDBCursor
	]) || t === "iterate" && r(e, [IDBIndex, IDBObjectStore]);
}
m((e) => ({
	...e,
	get(t, n, r) {
		return A(t, n) ? k : e.get(t, n, r);
	},
	has(t, n) {
		return A(t, n) || e.has(t, n);
	}
}));
// src/drafts.ts
function j() {
	return y("gitnotes-recovery", 1, {
		terminated() {
			M = void 0;
		},
		upgrade(e) {
			e.createObjectStore("notes", { keyPath: "id" }), e.createObjectStore("contents");
		}
	});
}
var M;
function N() {
	return M ??= j().catch((e) => {
		throw M = void 0, e;
	});
}
function P(e) {
	return e === void 0 || Number.isInteger(e) && e >= 0 && e <= 0xffffffff;
}
function F(e) {
	return typeof e.id == "string" && typeof e.name == "string" && Number.isFinite(e.timestamp) && Math.abs(e.timestamp) <= 864e13 && (e.bytes === void 0 || Number.isSafeInteger(e.bytes) && e.bytes >= 0) && (e.kind === void 0 || e.kind === "snapshot") && (e.revision === void 0 || typeof e.revision == "string") && (e.mergeScope === void 0 || typeof e.mergeScope == "string") && P(e.mergeCrc32) && P(e.bodyCrc32) && (e.recoveredBody === void 0 || typeof e.recoveredBody == "boolean");
}
async function I() {
	let e = await (await N()).getAll("notes"), t = [], n = [];
	for (let r of e) F(r) ? t.push(r) : n.push(r.id);
	return t.sort((e, t) => t.timestamp - e.timestamp), {
		items: t,
		invalid: n
	};
}
async function L() {
	return (await I()).items;
}
function R(e, t) {
	return !!t && F(t) && t.id === e.id && t.name === e.name && t.kind === e.kind && t.mergeScope === e.mergeScope && t.recoveredBody === e.recoveredBody && (e.bytes === void 0 || t.bytes === e.bytes) && t.revision === e.revision && t.mergeCrc32 === e.mergeCrc32 && t.bodyCrc32 === e.bodyCrc32 && t.timestamp === e.timestamp;
}
function z(e, t, n = !1) {
	if (!R(e, t)) throw Error(n ? "合併草稿資料已變更，請重新尋找相符的合併草稿。" : "救援版本已變更，請重新整理救援清單再確認");
}
async function B(e, t = !1) {
	let n = (await N()).transaction(["notes", "contents"]), [r, i] = await Promise.all([
		n.objectStore("notes").get(e.id),
		n.objectStore("contents").get(e.id),
		n.done
	]);
	return z(e, r, t), {
		current: r,
		text: i
	};
}
function V(e, t) {
	return (e.bodyCrc32 === void 0 || e.bodyCrc32 === t) && (e.mergeCrc32 === void 0 || e.mergeCrc32 === t);
}
function H(e, n) {
	return e.bodyCrc32 === void 0 && e.mergeCrc32 === void 0 ? !1 : !V(e, t(n));
}
async function U(e, t) {
	let { current: n, text: r } = await B(e, t !== void 0);
	if (typeof r != "string") throw Error("這筆救援紀錄的內文遺失或格式不正確");
	if (t !== void 0) {
		if (!t || n.mergeScope !== t || n.kind || n.recoveredBody) throw Error("合併草稿資料已變更，請重新尋找相符的合併草稿。");
		if (n.bytes !== void 0 && n.bytes !== new Blob([r]).size) throw Error("合併草稿的內文大小與救援紀錄不符。請從救援草稿核對原文或另存副本。");
		if (H(n, r)) throw Error("合併草稿的內文與儲存時不符。請從救援草稿核對原文或另存副本。");
	}
	return r;
}
var W = /* @__PURE__ */ new Set();
function G(e) {
	return W.has(e.id);
}
function K(e) {
	return "gitnotes.recovery." + e;
}
async function q(e) {
	if (G(e)) throw Error("目前筆記仍在使用這份救援草稿");
	if (e.kind === "snapshot" || !navigator.locks) return X(e);
	await navigator.locks.request(K(e.id), { ifAvailable: !0 }, async (t) => {
		if (!t) throw Error("其他視窗仍在使用這份救援草稿，請先關閉該筆記再試。");
		await X(e);
	});
}
var J = /* @__PURE__ */ new WeakMap();
async function Y(e, t, n) {
	let r = [e.done];
	try {
		r.push(t()), r.push(n()), e.commit?.();
	} catch (t) {
		J.set(e, t);
		try {
			e.abort();
		} finally {
			await Promise.allSettled(r);
		}
		throw t;
	}
	await Promise.all(r);
}
async function X(e) {
	z(e, await $(async (t) => {
		let n = t.objectStore("notes"), r = await n.get(e.id);
		return R(e, r) && await Y(t, () => n.delete(e.id), () => t.objectStore("contents").delete(e.id)), r;
	}).catch(() => {
		throw Error("無法刪除救援版本，請重新整理救援清單並確認後再試。");
	}));
}
async function Z(e, t) {
	await Q(e, t);
}
async function Q(e, n, r = {}) {
	let i = t(n);
	return $((t) => ee(t, e, n, i, r), { durability: "strict" });
}
async function $(e, t) {
	let n = N(), r = await n;
	try {
		let n = r.transaction(["notes", "contents"], "readwrite", t), i = n.done.catch((e) => {
			throw J.get(n) ?? e;
		}), [, a] = await Promise.all([i, e(n)]);
		return a;
	} catch (e) {
		throw M === n && (M = void 0, r.close()), e;
	}
}
async function ee(e, t, r, i, { candidate: a, preparedBytes: o }) {
	let s = e.objectStore("notes"), c = e.objectStore("contents");
	if (a !== void 0) {
		let [e, n] = await Promise.all([s.get(a), c.get(a)]);
		if (e && e.id === a && (t.kind !== "snapshot" || e.kind === "snapshot") && F(e) && e.name === t.name && V(e, i) && n === r) return !1;
	}
	let l = n(), u = o ?? new Blob([r]).size;
	return await Y(e, () => c.put(r, t.id), () => s.put({
		...t,
		revision: l,
		bytes: u,
		...t.mergeScope === void 0 ? { bodyCrc32: i } : { mergeCrc32: i }
	})), !0;
}
export { H as checksumMismatch, L as listDrafts, U as readDraft, q as removeDraft, Z as writeDraft };
