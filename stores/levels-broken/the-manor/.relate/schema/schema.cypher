CREATE RANGE INDEX `room_name` FOR (n:`Room`) ON (n.`name`);
CREATE RANGE INDEX `state_id` FOR (n:`State`) ON (n.`id`);
