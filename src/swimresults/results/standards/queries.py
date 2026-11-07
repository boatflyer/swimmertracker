from swimresults.results.standards.service import national_standards_payload


def national_standards(connection, arguments, access):
    response = {"standards": national_standards_payload()}
    return response
