SELECT
    r.rolsuper,
    has_database_privilege(current_user, current_database(), 'CREATE') AS can_create
FROM pg_roles AS r
WHERE r.rolname = current_user;
