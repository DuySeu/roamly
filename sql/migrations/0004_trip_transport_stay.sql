-- The trip form gains how the visitor travels (outbound, return, local) and where they stay;
-- both are optional JSON objects shaped like the request's transport and stay
ALTER TABLE trips
    ADD COLUMN transport jsonb NULL CHECK (transport IS NULL OR jsonb_typeof(transport) = 'object'),
    ADD COLUMN stay jsonb NULL CHECK (stay IS NULL OR jsonb_typeof(stay) = 'object');
