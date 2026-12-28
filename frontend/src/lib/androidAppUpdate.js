/**
 * Confronto versione shell Android vs APK pubblicato sul sito.
 */
import { App } from '@capacitor/app';
import { isNativeAndroid } from './nativePlatform';

export function parseVersionCode(value) {
  const n = Number.parseInt(String(value ?? '').trim(), 10);
  return Number.isFinite(n) && n > 0 ? n : 0;
}

export function androidUpdateNeeded(installedCode, publishedCode) {
  const installed = parseVersionCode(installedCode);
  const published = parseVersionCode(publishedCode);
  if (!published) return false;
  if (!installed) return true;
  return published > installed;
}

export async function readInstalledAndroidVersion() {
  if (!isNativeAndroid()) {
    return { native: false, versionName: '', versionCode: 0 };
  }
  try {
    const info = await App.getInfo();
    return {
      native: true,
      versionName: String(info?.version || ''),
      versionCode: parseVersionCode(info?.build),
    };
  } catch {
    return { native: true, versionName: '', versionCode: 0 };
  }
}

export function isAndroidBrowser() {
  if (typeof navigator === 'undefined') return false;
  return /android/i.test(navigator.userAgent || '');
}
