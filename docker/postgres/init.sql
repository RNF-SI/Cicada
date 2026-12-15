-- Script d'initialisation PostgreSQL pour CICADA
--
-- Exécuté SOUS L'IDENTITÉ DE L'UTILISATEUR DE L'APPLICATION (current_user) :
--   - base Docker : par l'entrypoint de l'image, avec POSTGRES_USER ;
--   - base existante : par cicada-prepare-db, qui crée d'abord PostGIS en
--     super-utilisateur (seule extension qui l'exige) puis lance ce script
--     avec le rôle de l'application.
-- Aucun nom d'utilisateur n'est donc écrit en dur.

-- PostGIS exige un super-utilisateur ; IF NOT EXISTS passe sans droit
-- particulier quand l'extension a déjà été créée.
CREATE EXTENSION IF NOT EXISTS postgis;
-- Extensions « de confiance » : créables par le propriétaire de la base
CREATE EXTENSION IF NOT EXISTS fuzzystrmatch;

-- Activation de l'extension UUID pour les clés uniques
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Création des schémas de l'application
-- Note : ces schémas sont aussi créés par les migrations Django (0001_create_schemas.py)
-- mais doivent pré-exister ici pour les GRANT et ALTER DEFAULT PRIVILEGES ci-dessous.
CREATE SCHEMA IF NOT EXISTS utilisateurs;
CREATE SCHEMA IF NOT EXISTS referentiels;
CREATE SCHEMA IF NOT EXISTS ref_nomenclatures;
CREATE SCHEMA IF NOT EXISTS ref_geo;
CREATE SCHEMA IF NOT EXISTS general;
CREATE SCHEMA IF NOT EXISTS fichiers;
CREATE SCHEMA IF NOT EXISTS ccd_commons;
CREATE SCHEMA IF NOT EXISTS ccd_notifications;
CREATE SCHEMA IF NOT EXISTS taxonomie;
CREATE SCHEMA IF NOT EXISTS ref_habitats;
CREATE SCHEMA IF NOT EXISTS ref_inpg;
CREATE SCHEMA IF NOT EXISTS ref_campanule;

-- Activation des extensions pour la recherche trigramme
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;

-- Configuration des permissions pour l'utilisateur de l'application
-- L'ordre des schémas suit le search_path Django (config/settings/base.py)
DO $$
DECLARE
    schema_name TEXT;
BEGIN
    FOR schema_name IN SELECT unnest(ARRAY[
        'utilisateurs', 'referentiels', 'ref_nomenclatures', 'ref_geo',
        'general', 'fichiers', 'ccd_commons', 'ccd_notifications',
        'taxonomie', 'ref_habitats', 'ref_inpg', 'ref_campanule'
    ])
    LOOP
        EXECUTE format('ALTER SCHEMA %I OWNER TO %I', schema_name, current_user);
        EXECUTE format('GRANT USAGE, CREATE ON SCHEMA %I TO %I', schema_name, current_user);
        EXECUTE format('GRANT ALL ON ALL TABLES IN SCHEMA %I TO %I', schema_name, current_user);
        EXECUTE format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA %I TO %I', schema_name, current_user);
        EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT ALL ON TABLES TO %I', schema_name, current_user);
        EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT USAGE, SELECT ON SEQUENCES TO %I', schema_name, current_user);
    END LOOP;
END
$$;

-- Permissions sur le schéma public (pour les tables Django internes : auth, sessions, etc.)
-- Verrouiller d'abord le pseudo-rôle PUBLIC (parité PostgreSQL < 15 / >= 15) pour que les rôles
-- dédiés aux modules externes (`cicada_mod_*`) n'héritent jamais du droit CREATE dans `public`.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO CURRENT_USER;
GRANT ALL ON ALL TABLES IN SCHEMA public TO CURRENT_USER;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO CURRENT_USER;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO CURRENT_USER;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO CURRENT_USER;

-- Message de confirmation
SELECT 'Base de données CICADA initialisée avec succès' AS status;