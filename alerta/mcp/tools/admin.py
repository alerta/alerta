import secrets

from alerta.mcp.server import get_client, tool
from alerta.mcp.utils import quote_id

# --- Users ---


@tool('admin')
async def list_users(page: int = 1, page_size: int = 50) -> dict:
    """List all users (requires admin:users scope).

    Args:
        page: Page number (1-based)
        page_size: Results per page
    """
    params = {'page': str(page), 'page-size': str(page_size)}
    return await get_client().get('/users', params=params)


@tool('admin')
async def get_user(user_id: str) -> dict:
    """Get a user by ID (requires admin:users scope).

    Args:
        user_id: The user ID
    """
    return await get_client().get(f'/user/{quote_id(user_id)}')


@tool('admin')
async def create_user(
    name: str,
    email: str,
    roles: list[str] | None = None,
    text: str = '',
) -> dict:
    """Create a new user (requires admin:users scope, basic auth provider only).

    The user gets a random password that is not returned, and must reset it to log in.

    Args:
        name: User's display name
        email: User's email address
        roles: List of roles (e.g. ["admin", "user"])
        text: Optional description
    """
    body: dict = {'name': name, 'email': email, 'password': secrets.token_urlsafe(32)}
    if roles:
        body['roles'] = roles
    if text:
        body['text'] = text

    result, _ = await get_client().post('/user', json=body)
    return result


@tool('admin')
async def update_user(
    user_id: str,
    name: str | None = None,
    email: str | None = None,
    roles: list[str] | None = None,
    text: str | None = None,
    status: str | None = None,
    attributes: dict | None = None,
) -> dict:
    """Update a user (requires admin:users scope). Only the fields given are changed.

    Args:
        user_id: The user ID
        name: User's display name
        email: User's email address
        roles: List of roles, replacing the current ones
        text: Description
        status: User status: active, inactive
        attributes: Custom key-value attributes, replacing the current ones
    """
    body = {k: v for k, v in {
        'name': name,
        'email': email,
        'roles': roles,
        'text': text,
        'status': status,
        'attributes': attributes,
    }.items() if v is not None}
    return await get_client().put(f'/user/{quote_id(user_id)}', json=body)


@tool('admin')
async def delete_user(user_id: str) -> dict:
    """Delete a user (requires admin:users scope).

    Args:
        user_id: The user ID
    """
    return await get_client().delete(f'/user/{quote_id(user_id)}')


# --- Groups ---

@tool('admin')
async def list_groups(page: int = 1, page_size: int = 50) -> dict:
    """List all groups.

    Args:
        page: Page number (1-based)
        page_size: Results per page
    """
    params = {'page': str(page), 'page-size': str(page_size)}
    return await get_client().get('/groups', params=params)


@tool('admin')
async def create_group(name: str, text: str = '') -> dict:
    """Create a new group.

    Args:
        name: Group name
        text: Optional description
    """
    body: dict = {'name': name}
    if text:
        body['text'] = text

    result, _ = await get_client().post('/group', json=body)
    return result


@tool('admin')
async def update_group(group_id: str, name: str | None = None, text: str | None = None) -> dict:
    """Update a group. Only the fields given are changed.

    Args:
        group_id: The group ID
        name: Group name
        text: Description
    """
    body = {k: v for k, v in {'name': name, 'text': text}.items() if v is not None}
    return await get_client().put(f'/group/{quote_id(group_id)}', json=body)


@tool('admin')
async def delete_group(group_id: str) -> dict:
    """Delete a group.

    Args:
        group_id: The group ID
    """
    return await get_client().delete(f'/group/{quote_id(group_id)}')


@tool('admin')
async def add_user_to_group(group_id: str, user_id: str) -> dict:
    """Add a user to a group.

    Args:
        group_id: The group ID
        user_id: The user ID to add
    """
    return await get_client().put(f'/group/{quote_id(group_id)}/user/{quote_id(user_id)}', json={})


@tool('admin')
async def remove_user_from_group(group_id: str, user_id: str) -> dict:
    """Remove a user from a group.

    Args:
        group_id: The group ID
        user_id: The user ID to remove
    """
    return await get_client().delete(f'/group/{quote_id(group_id)}/user/{quote_id(user_id)}')


# --- Permissions ---

@tool('admin')
async def list_permissions(page: int = 1, page_size: int = 50) -> dict:
    """List all permissions/roles.

    Args:
        page: Page number (1-based)
        page_size: Results per page
    """
    params = {'page': str(page), 'page-size': str(page_size)}
    return await get_client().get('/perms', params=params)


# --- Customers ---

@tool('admin')
async def list_customers(page: int = 1, page_size: int = 50) -> dict:
    """List all customers.

    Args:
        page: Page number (1-based)
        page_size: Results per page
    """
    params = {'page': str(page), 'page-size': str(page_size)}
    return await get_client().get('/customers', params=params)


@tool('admin')
async def create_customer(match: str, customer: str) -> dict:
    """Create a customer mapping.

    Args:
        match: Login email or domain to match (e.g. "example.com")
        customer: Customer name to assign
    """
    result, _ = await get_client().post('/customer', json={'match': match, 'customer': customer})
    return result


@tool('admin')
async def delete_customer(customer_id: str) -> dict:
    """Delete a customer mapping.

    Args:
        customer_id: The customer ID
    """
    return await get_client().delete(f'/customer/{quote_id(customer_id)}')


# --- API Keys ---

@tool('admin')
async def list_api_keys(page: int = 1, page_size: int = 50) -> dict:
    """List API keys, without the secret key values.

    Args:
        page: Page number (1-based)
        page_size: Results per page
    """
    params = {'page': str(page), 'page-size': str(page_size)}
    result = await get_client().get('/keys', params=params)
    result['keys'] = [
        {k: v for k, v in key.items() if k not in ('key', 'href')}
        for key in result.get('keys', [])
    ]
    return result


@tool('admin')
async def create_api_key(
    scopes: list[str],
    text: str = '',
    customer: str = '',
    user: str = '',
) -> dict:
    """Create an API key. The secret key value is not returned: read it in the web UI or with the alerta CLI.

    Args:
        scopes: List of scopes (e.g. ["read:alerts", "write:alerts"])
        text: Description of the key's purpose
        customer: Customer to scope the key to
        user: User to associate the key with
    """
    body: dict = {'scopes': scopes}
    if text:
        body['text'] = text
    if customer:
        body['customer'] = customer
    if user:
        body['user'] = user

    result, _ = await get_client().post('/key', json=body)
    data = {k: v for k, v in result.get('data', {}).items() if k not in ('key', 'href')}
    return {'status': result.get('status'), 'data': data}


@tool('admin')
async def delete_api_key(key: str) -> dict:
    """Delete (revoke) an API key.

    Args:
        key: The API key ID, as given by list_api_keys
    """
    return await get_client().delete(f'/key/{quote_id(key)}')
