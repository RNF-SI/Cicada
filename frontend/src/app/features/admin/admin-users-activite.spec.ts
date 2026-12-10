import { derniereActivite, donneesAssignationSites, peutRetirerDeLOrganisme } from './admin-users.component';

/** #771 — colonne « Dernière activité » de la liste des utilisateurs. */
describe('derniereActivite (#771)', () => {
  it('prend la dernière activité, plus récente que la dernière connexion', () => {
    expect(derniereActivite({ derniere_activite: '2026-10-28T09:00:00Z', last_login: '2026-10-01T08:00:00Z' }))
      .toBe('2026-10-28T09:00:00Z');
  });

  it('retombe sur la dernière connexion pour un compte pas revu depuis la mise à jour', () => {
    expect(derniereActivite({ derniere_activite: null, last_login: '2026-10-01T08:00:00Z' }))
      .toBe('2026-10-01T08:00:00Z');
  });

  it('rien du tout : jamais', () => {
    expect(derniereActivite({})).toBeNull();
  });
});

/** #895 — « Assigner un site (référent) » propose les sites de l'organisme de la personne. */
describe('donneesAssignationSites (#895)', () => {
  const personne = {
    id: 5, email: 'agnes@example.org', nom: 'Martin', prenom: 'Agnès',
    organisme: 'CEN Test', organismeId: 3, organismeUuid: 'uuid-3',
    sites: [{ id: 11, slug: 'marais', nom: 'Marais', isReferent: true }],
  };

  it('transmet l\'organisme de la personne, dont la fenêtre tire les sites à proposer', () => {
    const { user } = donneesAssignationSites(personne);
    expect(user.organisme).toEqual({ id_organisme: 3, uuid_organisme: 'uuid-3', nom_organisme: 'CEN Test' });
    expect(user.sites_lies).toEqual([{ site: { id_site: 11, slug: 'marais', nom_site: 'Marais', active: true }, referent: true }]);
  });

  it('transmet le slug des sites liés : la fenêtre en tire l\'adresse /sites/<slug>/… (404 sans lui)', () => {
    const { user } = donneesAssignationSites(personne);
    expect(user.sites_lies[0].site.slug).toBe('marais');
  });

  it('sans organisme, n\'en invente pas', () => {
    const { user } = donneesAssignationSites({ ...personne, organismeId: 0, organismeUuid: undefined });
    expect(user.organisme).toBeUndefined();
  });
});

/** #896 — « Retirer de l'organisme » suit la règle du serveur (`peut_administrer`). */
describe('peutRetirerDeLOrganisme (#896)', () => {
  it('pas sur un autre administrateur d\'organisme, que le serveur refuse', () => {
    expect(peutRetirerDeLOrganisme({ peutAdministrer: false, organismeId: 3 }, 3)).toBe(false);
  });

  it('sur un membre de son organisme que le serveur laisse administrer', () => {
    expect(peutRetirerDeLOrganisme({ peutAdministrer: true, organismeId: 3 }, 3)).toBe(true);
  });

  it('jamais sur un compte d\'un autre organisme', () => {
    expect(peutRetirerDeLOrganisme({ peutAdministrer: true, organismeId: 4 }, 3)).toBe(false);
  });
});
