import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getAndroidAppManifest } from '../api';
import { androidUpdateNeeded, readInstalledAndroidVersion } from '../lib/androidAppUpdate';
import { isNativeAndroid } from '../lib/nativePlatform';

export default function AndroidAppUpdateBanner() {
  const [info, setInfo] = useState(null);

  useEffect(() => {
    if (!isNativeAndroid()) return undefined;
    let cancelled = false;
    (async () => {
      try {
        const [manifest, local] = await Promise.all([
          getAndroidAppManifest(),
          readInstalledAndroidVersion(),
        ]);
        if (cancelled) return;
        if (!manifest?.available) return;
        if (!androidUpdateNeeded(local.versionCode, manifest.version_code)) return;
        setInfo({ manifest, local });
      } catch {
        /* rete / API non disponibili */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  if (!info) return null;

  return (
    <div className="mx-3 mt-2 rounded-lg border border-amber-400/70 bg-amber-950/80 px-3 py-2 text-amber-50 text-sm flex flex-col sm:flex-row sm:items-center gap-2">
      <div className="min-w-0 flex-1">
        Aggiornamento app Android disponibile:{' '}
        <strong>{info.manifest.version_name}</strong>
        {info.local.versionName ? ` (ora ${info.local.versionName})` : ''}.
      </div>
      <Link
        to="/android"
        className="min-h-11 inline-flex items-center justify-center rounded bg-amber-300 text-gray-900 font-bold px-3"
      >
        Aggiorna
      </Link>
    </div>
  );
}
