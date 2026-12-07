DROP TABLE IF EXISTS nyc_311_service.t_311;
CREATE TABLE nyc_311_service.t_311 AS
SELECT * FROM nyc_311_service.vw_311;

CREATE INDEX ix_borough   ON nyc_311_service.t_311 (borough(30));
CREATE INDEX ix_agency    ON nyc_311_service.t_311 (agency(30));
CREATE INDEX ix_complaint ON nyc_311_service.t_311 (complaint_type(50));
CREATE INDEX ix_channel   ON nyc_311_service.t_311 (channel(30));
CREATE INDEX ix_valid     ON nyc_311_service.t_311 (is_valid_closed);

CREATE USER IF NOT EXISTS 'agent_ro'@'localhost' IDENTIFIED BY 'CHANGE_ME';
GRANT SELECT ON nyc_311_service.t_311 TO 'agent_ro'@'localhost';
FLUSH PRIVILEGES;