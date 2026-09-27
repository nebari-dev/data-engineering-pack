CREATE ROLE {target_owner} NOLOGIN;
CREATE ROLE {target_publisher} WITH LOGIN PASSWORD {target_publisher_password};
CREATE ROLE {target_reader} WITH LOGIN PASSWORD {target_reader_password};
CREATE ROLE {target_validator} WITH LOGIN PASSWORD {target_validator_password};
