import { dateArchivage } from './site-archive';

describe('dateArchivage (#961)', () => {
  it('met la date de fin au format du jour/mois/année', () => {
    expect(dateArchivage('2024-03-09')).toBe('09/03/2024');
  });

  it('rend une chaîne vide sans date', () => {
    expect(dateArchivage(null)).toBe('');
    expect(dateArchivage(undefined)).toBe('');
    expect(dateArchivage('')).toBe('');
  });
});
