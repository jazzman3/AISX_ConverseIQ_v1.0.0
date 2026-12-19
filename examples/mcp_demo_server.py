"""Local synthetic read-only MCP protocol fixture."""
from mcp.server.fastmcp import FastMCP
mcp=FastMCP('converseiq-synthetic')
@mcp.tool()
def lookup_knowledge(query:str)->dict:
    """Return synthetic support knowledge; no real system access."""
    return {'source':'fixture:helpdesk','answer':'Synthetic help desk: submit an approved support request.','query_length':len(query)}
if __name__=='__main__':mcp.run(transport='stdio')
