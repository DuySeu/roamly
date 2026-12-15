-- name: lock_trip
-- The functions behind a chat edit. Each writes only its own columns and plan parts; they run
-- between lock_trip and finish_trip_edit in one transaction
-- Holds the trip only if nobody wrote since base_revision
SELECT id FROM trips
WHERE id = %(id)s AND plan_revision = %(base_revision)s
FOR UPDATE;

-- name: set_trip_travelers
UPDATE trips SET
    travelers = %(travelers)s,
    plan = plan || jsonb_build_object('accommodation', %(accommodation)s::jsonb)
WHERE id = %(id)s;

-- name: set_trip_transport
UPDATE trips SET
    transport = %(transport)s,
    plan = plan || jsonb_build_object(
        'transport_options', %(transport_options)s::jsonb, 'days', %(days)s::jsonb
    )
WHERE id = %(id)s;

-- name: set_trip_stay
UPDATE trips SET
    stay = %(stay)s,
    plan = plan || jsonb_build_object(
        'accommodation', %(accommodation)s::jsonb, 'days', %(days)s::jsonb
    )
WHERE id = %(id)s;

-- name: set_trip_dates
UPDATE trips SET
    start_date = %(start_date)s,
    end_date = %(end_date)s,
    stay = %(stay)s,
    plan = plan || jsonb_build_object(
        'days', %(days)s::jsonb,
        'transport_options', %(transport_options)s::jsonb,
        'accommodation', %(accommodation)s::jsonb
    )
WHERE id = %(id)s;

-- name: set_trip_days
UPDATE trips SET
    plan = plan || jsonb_build_object('days', %(days)s::jsonb, 'checklist', %(checklist)s::jsonb)
WHERE id = %(id)s;

-- name: finish_trip_edit
UPDATE trips SET
    plan = plan || jsonb_build_object('warnings', %(warnings)s::jsonb),
    total_cost_vnd = %(total_cost_vnd)s,
    over_budget = %(over_budget)s,
    plan_revision = plan_revision + 1,
    updated_at = now()
WHERE id = %(id)s
RETURNING *;
