using System.IdentityModel.Tokens.Jwt;
using System.Security.Claims;
using System.Text;
using EleNoct.Api.Data;
using EleNoct.Api.Models;
using Microsoft.AspNetCore.Mvc;
using Microsoft.IdentityModel.Tokens;

namespace EleNoct.Api.Controllers;

[ApiController]
[Route("api/[controller]")]
public class AuthController : ControllerBase
{
    private readonly IConfiguration _config;

    public AuthController(IConfiguration config)
    {
        _config = config;
    }

    [HttpPost("login")]
    public IActionResult Login([FromBody] LoginRequest request)
    {
        var user = DataStore.Users.FirstOrDefault(u =>
            u.Username == request.Username && u.Password == request.Password);

        if (user == null)
            return Unauthorized(ApiResponse<string>.Fail("Invalid username or password"));

        var token = GenerateJwtToken(user);

        var response = new LoginResponse
        {
            Token = token,
            Username = user.Username,
            Role = user.Role,
            FullName = user.FullName
        };

        return Ok(ApiResponse<LoginResponse>.Ok(response, "Login successful"));
    }

    private string GenerateJwtToken(User user)
    {
        var key = new SymmetricSecurityKey(
            Encoding.UTF8.GetBytes(_config["Jwt:Key"] ?? "EleNoctSuperSecretKeyThatIs256BitsLong!"));

        var claims = new[]
        {
            new Claim(ClaimTypes.NameIdentifier, user.Id.ToString()),
            new Claim(ClaimTypes.Name, user.Username),
            new Claim(ClaimTypes.Role, user.Role),
            new Claim("fullName", user.FullName)
        };

        var creds = new SigningCredentials(key, SecurityAlgorithms.HmacSha256);

        var token = new JwtSecurityToken(
            issuer: _config["Jwt:Issuer"] ?? "EleNoct",
            audience: _config["Jwt:Audience"] ?? "EleNoctApp",
            claims: claims,
            expires: DateTime.UtcNow.AddHours(8),
            signingCredentials: creds);

        return new JwtSecurityTokenHandler().WriteToken(token);
    }
}
