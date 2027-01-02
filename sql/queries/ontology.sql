-- name: lock_nodes
LOCK TABLE ontology_nodes IN EXCLUSIVE MODE;

-- name: delete_nodes
DELETE FROM ontology_nodes;

-- name: insert_node
INSERT INTO ontology_nodes (type, key, label, props)
VALUES (%(type)s, %(key)s, %(label)s, %(props)s);

-- name: node_ids
SELECT type, key, id FROM ontology_nodes;

-- name: insert_edge
INSERT INTO ontology_edges (type, source_id, target_id)
VALUES (%(type)s, %(source_id)s, %(target_id)s);

-- name: count_by_type
SELECT type, count(*) FROM ontology_nodes GROUP BY type;

-- name: search_nodes
-- name_key is the search text as a place key; only the last part of a shared node's key is compared,
-- because the first parts are its country and destination
SELECT id, type, label, props
FROM ontology_nodes
WHERE type = ANY(%(types)s)
  AND (
    %(q)s = ''
    OR strpos(lower(label), lower(%(q)s)) > 0
    OR (
      %(name_key)s <> '' AND type = ANY(%(shared_types)s)
      AND strpos(regexp_replace(key, '^.*[:/]', ''), %(name_key)s) > 0
    )
  )
ORDER BY type, label, id
LIMIT %(limit)s;

-- name: get_node
SELECT id, type, label, props FROM ontology_nodes WHERE id = %(id)s AND type = ANY(%(types)s);

-- name: neighbours
SELECT edge, direction, id, type, label, props
FROM (
  SELECT e.type AS edge, 'out' AS direction, e.target_id AS other_id
  FROM ontology_edges e WHERE e.source_id = %(id)s
  UNION ALL
  SELECT e.type, 'in', e.source_id
  FROM ontology_edges e WHERE e.target_id = %(id)s
) links
JOIN ontology_nodes n ON n.id = links.other_id
WHERE links.edge = ANY(%(edges)s) AND n.type = ANY(%(types)s)
ORDER BY type, label, id, edge
LIMIT %(limit)s;

-- name: destination_trips
-- One row per trip, newest first within a destination; costs are for the whole group
SELECT d.id, d.label AS name, d.props ->> 'country' AS country, t.props AS trip,
  ARRAY(
    SELECT s.key FROM ontology_edges e JOIN ontology_nodes s ON s.id = e.target_id
    WHERE e.source_id = t.id AND e.type = 'has_style'
  ) AS styles,
  ARRAY(
    SELECT s.key::int FROM ontology_edges e JOIN ontology_nodes s ON s.id = e.target_id
    WHERE e.source_id = t.id AND e.type = 'in_season'
  ) AS months,
  (
    SELECT avg((v.props ->> 'rating')::numeric)::float
    FROM ontology_edges e JOIN ontology_nodes v ON v.id = e.target_id
    WHERE e.source_id = t.id AND e.type = 'has_visit'
  ) AS rating,
  costs.kind, costs.travel, costs.other
FROM ontology_nodes d
JOIN ontology_edges trip_to ON trip_to.target_id = d.id AND trip_to.type = 'to'
JOIN ontology_nodes t ON t.id = trip_to.source_id
-- The importer stores either the actual costs of a trip or its planned ones, never both
CROSS JOIN LATERAL (
  SELECT min(x.props ->> 'kind') AS kind,
    coalesce(sum((x.props ->> 'amount_vnd')::numeric)
      FILTER (WHERE x.props ->> 'category' = 'transport'), 0) AS travel,
    coalesce(sum((x.props ->> 'amount_vnd')::numeric)
      FILTER (WHERE x.props ->> 'category' IS DISTINCT FROM 'transport'), 0) AS other
  FROM ontology_edges e JOIN ontology_nodes x ON x.id = e.target_id
  WHERE e.source_id = t.id AND e.type = 'has_expense'
) costs
WHERE d.type = 'Destination' AND (%(id)s::bigint IS NULL OR d.id = %(id)s)
ORDER BY d.label, d.id, t.props ->> 'start_date' DESC, t.id;

-- name: destination_places
-- The places of each destination, those in most trips first
SELECT d.id, p.label
FROM ontology_nodes d
JOIN ontology_edges e ON e.target_id = d.id AND e.type = 'in_destination'
JOIN ontology_nodes p ON p.id = e.source_id
JOIN ontology_edges visited ON visited.target_id = p.id AND visited.type = 'at'
JOIN ontology_edges made ON made.target_id = visited.source_id AND made.type = 'has_visit'
WHERE d.type = 'Destination' AND (%(id)s::bigint IS NULL OR d.id = %(id)s)
GROUP BY d.id, p.id, p.label
ORDER BY d.id, count(DISTINCT made.source_id) DESC, p.label;
