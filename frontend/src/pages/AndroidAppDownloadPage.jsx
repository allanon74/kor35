import React, { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Download, Smartphone } from 'lucide-react';
import { downloadAndroidApk, getAndroidAppManifest } from '../api';
import {
  androidUpdateNeeded,
  isAndroidBrowser,
  readInstalledAndroidVersion,
} from '../lib/androidAppUpdate';
import { isNativeAndroid } from '../lib/nativePlatform';

export default function AndroidAppDownloadPage() {
  const [manifest, setManifest] = useState(null);
  const [installed, setInstalled] = useState({ native: false, versionName: '', versionCode: 0 });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const androidBrowser = useMemo(() => isAndroidBrowser(), []);
  const native = isNativeAndroid();

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [data, local] = await Promise.all([
          getAndroidAppManifest(),
          readInstalledAndroidVersion(),
        ]);
        if (cancelled) return;
        setManifest(data);
        setInstalled(local);
      } catch (e) {
        if (!cancelled) setError(e?.message || 'Impossibile leggere lo stato APK.');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const needsUpdate = native && androidUpdateNeeded(installed.versionCode, manifest?.version_code);
  const upToDate = native && manifest?.version_code && !needsUpdate;

  const onDownload = async () => {
    setBusy(true);
    setError('');
    try {
      await downloadAndroidApk();
    } catch (e) {
      setError(e?.message || 'Download non riuscito.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-3xl mx-auto px-4 py-6 space-y-5">
        <div className="flex items-start gap-3">
          <Smartphone className="text-[var(--wiki-brand)] shrink-0 mt-1" size={28} />
          <div className="min-w-0">
            <h1 className="text-2xl font-black text-[var(--wiki-brand)]">App Android KOR35</h1>
            <p className="text-sm text-stone-700 mt-1">
              Shell nativa della web app: notifiche, fotocamera QR e login restano nell&apos;app.
              Per ora è disponibile solo Android.
            </p>
          </div>
        </div>

        {error ? (
          <div className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800">{error}</div>
        ) : null}

        <section className="rounded-xl border border-stone-300 bg-white p-4 space-y-2">
          <h2 className="font-bold text-stone-900">Stato versione</h2>
          {!manifest ? (
            <p className="text-sm text-stone-600">Caricamento…</p>
          ) : (
            <>
              <p className="text-sm text-stone-700">
                Pubblicata:{' '}
                <strong>
                  {manifest.version_name || '—'} ({manifest.version_code || 0})
                </strong>
              </p>
              {native ? (
                <p className="text-sm text-stone-700">
                  Installata su questo telefono:{' '}
                  <strong>
                    {installed.versionName || '—'} ({installed.versionCode || 0})
                  </strong>
                </p>
              ) : (
                <p className="text-sm text-stone-600">
                  Apri questa pagina dall&apos;app Android per confrontare la versione installata.
                </p>
              )}
              {needsUpdate ? (
                <p className="text-sm font-bold text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-3">
                  È disponibile un aggiornamento. Scarica e installa l&apos;APK qui sotto.
                </p>
              ) : null}
              {upToDate ? (
                <p className="text-sm font-bold text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg p-3">
                  L&apos;app installata è aggiornata.
                </p>
              ) : null}
              {!manifest.available ? (
                <p className="text-sm text-stone-700">
                  Il download non è disponibile
                  {manifest.download_mode === 'staff'
                    ? ' (riservato allo staff: accedi con un account staff).'
                    : manifest.download_mode === 'off'
                      ? ' (pubblicazione disattivata dallo staff).'
                      : '.'}
                </p>
              ) : null}
            </>
          )}
        </section>

        {manifest?.available ? (
          <button
            type="button"
            onClick={onDownload}
            disabled={busy}
            className="w-full sm:w-auto min-h-11 inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--wiki-brand)] text-white font-bold px-4 py-2 disabled:opacity-60"
          >
            <Download size={18} />
            {busy ? 'Download…' : `Scarica APK ${manifest.version_name || ''}`.trim()}
          </button>
        ) : null}

        <section className="rounded-xl border border-stone-300 bg-white p-4 space-y-3">
          <h2 className="font-bold text-stone-900">Istruzioni (solo Android)</h2>
          {!androidBrowser && !native ? (
            <p className="text-sm text-amber-900 bg-amber-50 border border-amber-200 rounded-lg p-3">
              Questa pagina va usata da un telefono Android. Su PC puoi comunque scaricare l&apos;APK e copiarlo sul dispositivo.
            </p>
          ) : null}
          <ol className="list-decimal pl-5 space-y-2 text-sm text-stone-800">
            <li>Apri questa pagina dal telefono Android (Chrome va bene).</li>
            <li>Tocca <strong>Scarica APK</strong> e attendi il file <span className="font-mono">kor35-android.apk</span>. Dentro l&apos;app il download compare nella barra delle notifiche.</li>
            <li>
              Apri il file scaricato. Se Android lo blocca: Impostazioni → consenti installazione
              da questa origine (Chrome o File).
            </li>
            <li>Conferma l&apos;installazione. Se c&apos;era già KOR35, Android aggiorna l&apos;app.</li>
            <li>Avvia KOR35 e concedi <strong>fotocamera</strong>, <strong>microfono</strong> e <strong>notifiche</strong>.</li>
            <li>
              Torna su questa pagina dall&apos;app: deve comparire «L&apos;app installata è aggiornata».
            </li>
          </ol>
          <p className="text-xs text-stone-600">
            La PWA in Chrome è un canale diverso: le notifiche della shell usano FCM, non Web Push.
          </p>
        </section>

        <Link to="/" className="inline-flex min-h-11 items-center text-sm font-bold text-[var(--wiki-brand)]">
          ← Torna alla wiki
        </Link>
      </div>
    </div>
  );
}
