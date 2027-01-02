-- The shared collection of real trips, imported from Excel files by scripts/import_trips.py.
-- type has no CHECK on purpose: src/domain/ontology.py lists the node and edge types, and changing
-- that list must not need a migration.
CREATE TABLE ontology_nodes (
    id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    type  text NOT NULL,
    key   text NOT NULL,
    label text NOT NULL,
    props jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(props) = 'object'),
    UNIQUE (type, key)
);

CREATE TABLE ontology_edges (
    type      text NOT NULL,
    source_id bigint NOT NULL REFERENCES ontology_nodes (id) ON DELETE CASCADE,
    target_id bigint NOT NULL REFERENCES ontology_nodes (id) ON DELETE CASCADE,
    PRIMARY KEY (source_id, type, target_id)
);
CREATE INDEX ontology_edges_target_idx ON ontology_edges (target_id);
