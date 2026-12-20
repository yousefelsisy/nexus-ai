# Shared Types (placeholder)

This directory will contain shared TypeScript types and interfaces that are used by both the desktop and web clients. Following the architecture principle: "One shared backend API and domain model for desktop and web clients; no duplicated business logic in clients."

## Current contents

This is a placeholder for Phase 1+. The frontend will define types that match the backend API contracts.

## Planned contents

- `types/`: Core domain types (Employee, Task, Company, etc.)
- `api/`: API response/request types
- `utils/`: Shared utility types
- `validation/`: Shared validation schemas

## Usage

```typescript
import type { Employee, TaskStatus } from '@/shared/types'
```

## Architecture notes

All types should be derived from the API contract. The backend is the source of truth for data structures.