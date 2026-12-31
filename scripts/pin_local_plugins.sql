-- MoviePilot 3.1.x / PostgreSQL. Back up pluginidentity before applying.
-- Use psql -v apply=true -f scripts/pin_local_plugins.sql to persist the change.
\set ON_ERROR_STOP on
\if :{?apply}
\else
\set apply false
\endif

BEGIN;
SET LOCAL lock_timeout = '3s';
LOCK TABLE public.plugininstallation IN SHARE ROW EXCLUSIVE MODE;
LOCK TABLE public.pluginidentity IN SHARE ROW EXCLUSIVE MODE;

CREATE TEMP TABLE local_plugin_targets ON COMMIT DROP AS
SELECT unnest(ARRAY[
    'autosubscribe', 'brushflow', 'downloadguard', 'hitandrun', 'iyuuautoseed', 'mcpserver',
    'subscribeassistantenhanced', 'torrentcleanup', 'torrenttransfer', 'tvdbdiscover'
]) AS plugin_id;

DO $preflight$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM public.plugininstallation AS installation
        JOIN local_plugin_targets AS target
          ON lower(installation.plugin_id) = target.plugin_id
    ) THEN
        RAISE EXCEPTION 'Finish the targeted plugin installation transactions first';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM local_plugin_targets AS target
        LEFT JOIN public.pluginidentity AS identity
          ON identity.normalized_plugin_id = target.plugin_id
        WHERE identity.payload_source_type IS DISTINCT FROM 'local'
           OR identity.package_generation IS DISTINCT FROM 'v3'
           OR identity.payload_source_key IS NOT NULL
           OR identity.declared_version IS NULL
           OR identity.payload_receipt IS NULL
           OR identity.payload_applied_at IS NULL
    ) THEN
        RAISE EXCEPTION 'Install a local V3 package for every target before pinning';
    END IF;
END
$preflight$;

UPDATE public.pluginidentity AS identity
SET trusted_source_type = 'unknown',
    trusted_source_key = NULL,
    binding_basis = 'local_only',
    bound_at = NULL,
    updated_at = to_char(clock_timestamp() AT TIME ZONE 'UTC',
                         'YYYY-MM-DD"T"HH24:MI:SS.US') || '+00:00',
    revision = identity.revision + 1
FROM local_plugin_targets AS target
WHERE identity.normalized_plugin_id = target.plugin_id
  AND (identity.binding_basis <> 'local_only'
    OR identity.trusted_source_type <> 'unknown'
    OR identity.trusted_source_key IS NOT NULL
    OR identity.bound_at IS NOT NULL);

SELECT identity.plugin_id, identity.declared_version, identity.binding_basis, identity.revision
FROM public.pluginidentity AS identity
JOIN local_plugin_targets AS target ON identity.normalized_plugin_id = target.plugin_id
ORDER BY identity.plugin_id;

\if :apply
COMMIT;
\else
ROLLBACK;
\endif
