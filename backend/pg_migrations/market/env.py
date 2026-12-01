"""Only explicit supplied connections; no secrets in Alembic configuration."""
from alembic import context

if context.is_offline_mode():
    context.configure(dialect_name='postgresql', transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    connection = context.config.attributes.get('connection')
    if connection is None or connection.dialect.name != 'postgresql':
        raise RuntimeError('Explicit PostgreSQL connection required')
    context.configure(connection=connection, transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()
