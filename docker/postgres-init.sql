-- Runs once, when the volume is first created: a separate database for the tests,
-- which drop and recreate the schema freely.
CREATE DATABASE rift_test OWNER rift;
