-- Executed by the PostgreSQL image during first initialization of the database.
-- The app owns its tables and can create them, but has no cluster administration role.
\set ON_ERROR_STOP on
\set app_password `cat /run/secrets/postgres_password`
CREATE ROLE shiftrelay LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD :'app_password';
\unset app_password
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO shiftrelay;
