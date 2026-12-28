import { describe, expect, it } from 'vitest';
import { androidUpdateNeeded, parseVersionCode } from './androidAppUpdate';

describe('androidAppUpdate', () => {
  it('parseVersionCode accetta solo interi positivi', () => {
    expect(parseVersionCode('2')).toBe(2);
    expect(parseVersionCode('')).toBe(0);
    expect(parseVersionCode('x')).toBe(0);
  });

  it('segnala aggiornamento se il pubblicato è più recente', () => {
    expect(androidUpdateNeeded(1, 2)).toBe(true);
    expect(androidUpdateNeeded(2, 2)).toBe(false);
    expect(androidUpdateNeeded(3, 2)).toBe(false);
    expect(androidUpdateNeeded(0, 2)).toBe(true);
    expect(androidUpdateNeeded(2, 0)).toBe(false);
  });
});
