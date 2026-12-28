import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  getStaffAndroidApp,
  updateStaffAndroidApp,
  uploadStaffAndroidApk,
} from '../api';
import {
  StaffToolPageTitle,
  StaffToolShell,
  staffPanelClass,
  staffMutedClass,
} from '../staff/StaffToolShell';

const MODES = [
  { id: 'off', label: 'No — non pubblicare' },
  { id: 'staff', label: 'Solo staff' },
  { id: 'all', label: 'Tutti' },
];

export default function AndroidApkStaffPanel({ onLogout }) {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [okMsg, setOkMsg] = useState('');
  const [mode, setMode] = useState('off');
  const [versionName, setVersionName] = useState('1.1.1');
  const [versionCode, setVersionCode] = useState('3');
  const [file, setFile] = useState(null);
  const [manifest, setManifest] = useState(null);

  const applyManifest = (data) => {
    setManifest(data);
    setMode(data?.download_mode || 'off');
    if (data?.version_name) setVersionName(data.version_name);
    if (data?.version_code) setVersionCode(String(data.version_code));
  };

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await getStaffAndroidApp(onLogout);
        if (!cancelled) applyManifest(data);
      } catch (e) {
        if (!cancelled) setError(e?.message || 'Impossibile caricare la configurazione APK.');
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [onLogout]);

  const saveMode = async () => {
    setSaving(true);
    setError('');
    setOkMsg('');
    try {
      const data = await updateStaffAndroidApp(
        {
          download_mode: mode,
          version_name: versionName,
          version_code: Number(versionCode) || 0,
        },
        onLogout,
      );
      applyManifest(data);
      setOkMsg('Visibilità download salvata.');
    } catch (e) {
      setError(e?.message || 'Salvataggio fallito.');
    } finally {
      setSaving(false);
    }
  };

  const upload = async () => {
    if (!file) {
      setError('Scegli un file .apk.');
      return;
    }
    setSaving(true);
    setError('');
    setOkMsg('');
    try {
      const data = await uploadStaffAndroidApk(
        {
          file,
          versionName,
          versionCode,
          downloadMode: mode,
        },
        onLogout,
      );
      applyManifest(data);
      setFile(null);
      setOkMsg('APK caricata e pubblicata secondo la visibilità scelta.');
    } catch (e) {
      setError(e?.message || 'Upload fallito.');
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <div className="p-4 text-gray-400">Caricamento pubblicazione APK…</div>;
  }

  return (
    <StaffToolShell maxWidth="3xl">
      <StaffToolPageTitle
        title="APK Android"
        description="Download dalla wiki, visibilità e controllo versione."
      />
      <div className="space-y-4">
        {error ? <div className="rounded-lg border border-red-700 bg-red-950/50 p-3 text-sm text-red-100">{error}</div> : null}
        {okMsg ? <div className="rounded-lg border border-emerald-700 bg-emerald-950/40 p-3 text-sm text-emerald-100">{okMsg}</div> : null}

        <div className={staffPanelClass}>
          <h3 className="font-bold text-white mb-3">Chi può scaricare l&apos;APK</h3>
          <div className="space-y-2">
            {MODES.map((item) => (
              <label key={item.id} className="flex items-center gap-3 min-h-11 text-sm text-gray-200">
                <input
                  type="radio"
                  name="apk-mode"
                  checked={mode === item.id}
                  onChange={() => setMode(item.id)}
                />
                {item.label}
              </label>
            ))}
          </div>
          <button
            type="button"
            onClick={saveMode}
            disabled={saving}
            className="mt-4 min-h-11 rounded-lg bg-violet-700 hover:bg-violet-600 px-4 font-bold text-white disabled:opacity-60"
          >
            Salva visibilità
          </button>
        </div>

        <div className={staffPanelClass}>
          <h3 className="font-bold text-white mb-3">Carica APK</h3>
          <p className={`${staffMutedClass} mb-3`}>
            Compila con <span className="font-mono">make android-apk</span>, poi carica
            il file APK indicando versione nome e codice (oggi 1.1.1 / 3).
          </p>
          <label className="block text-sm text-gray-300 mb-1">versionName</label>
          <input
            className="w-full min-h-11 rounded border border-gray-600 bg-gray-950 px-3 text-white mb-3"
            value={versionName}
            onChange={(e) => setVersionName(e.target.value)}
          />
          <label className="block text-sm text-gray-300 mb-1">versionCode</label>
          <input
            className="w-full min-h-11 rounded border border-gray-600 bg-gray-950 px-3 text-white mb-3"
            value={versionCode}
            onChange={(e) => setVersionCode(e.target.value)}
            inputMode="numeric"
          />
          <input
            type="file"
            accept=".apk,application/vnd.android.package-archive"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
            className="block w-full text-sm text-gray-300 mb-3"
          />
          <button
            type="button"
            onClick={upload}
            disabled={saving}
            className="min-h-11 rounded-lg bg-emerald-700 hover:bg-emerald-600 px-4 font-bold text-white disabled:opacity-60"
          >
            Carica APK
          </button>
          {manifest?.file_present ? (
            <p className="text-xs text-gray-400 mt-3">
              File presente. Ultimo caricamento: {manifest.updated_at || 'n.d.'}
            </p>
          ) : (
            <p className="text-xs text-amber-300 mt-3">Nessun APK caricato.</p>
          )}
        </div>

        <Link to="/android" className="inline-flex min-h-11 items-center text-sky-300 font-bold">
          Apri pagina download wiki /android
        </Link>
      </div>
    </StaffToolShell>
  );
}
