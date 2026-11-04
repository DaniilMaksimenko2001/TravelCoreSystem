using System.Net.Http.Json;
using TravelCoreClient.Models;

namespace TravelCoreClient.Services
{
    public static class UsersService
    {
        public static async Task<List<UserReadDto>> GetAllAsync()
        {
            using var response = await ApiClient.Http.GetAsync("users");
            await ApiErrors.ThrowIfErrorAsync(response);
            return await response.Content.ReadFromJsonAsync<List<UserReadDto>>() ?? new();
        }
    }
}
