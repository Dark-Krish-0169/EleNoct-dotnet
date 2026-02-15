using System.Security.Claims;
using EleNoct.Api.Data;
using EleNoct.Api.Models;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;

namespace EleNoct.Api.Controllers;

[ApiController]
[Route("api/[controller]")]
[Authorize]
public class UserController : ControllerBase
{
    [HttpGet]
    [Authorize(Roles = "Admin")]
    public IActionResult GetAll()
    {
        var users = DataStore.Users.Select(u => new
        {
            u.Id,
            u.Username,
            u.Role,
            u.Email,
            u.FullName
        });
        return Ok(ApiResponse<object>.Ok(users));
    }

    [HttpGet("me")]
    public IActionResult GetMe()
    {
        var userId = User.FindFirst(ClaimTypes.NameIdentifier)?.Value;
        var user = DataStore.Users.FirstOrDefault(u => u.Id.ToString() == userId);
        if (user == null)
            return NotFound(ApiResponse<string>.Fail("User not found"));

        return Ok(ApiResponse<object>.Ok(new
        {
            user.Id,
            user.Username,
            user.Role,
            user.Email,
            user.FullName
        }));
    }
}
