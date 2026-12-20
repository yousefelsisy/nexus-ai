# Alembic Migrations

This directory contains database migrations for the NEXUS AI backend.

## Running Migrations

### Initial Setup
```bash
# Create the migrations directory
alembic init alembic

# Apply migrations
alembic upgrade head

# Create a new migration
alembic revision --autogenerate -m "description"
```

### Development
```bash
# View current schema
alembic current

# Show migration history
alembic history

# Downgrade (for testing)
alembic downgrade -1
```