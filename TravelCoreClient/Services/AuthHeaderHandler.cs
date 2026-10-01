using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;

namespace TravelCoreClient.Services
{
    public class AuthHeaderHandler : DelegatingHandler
    {
        protected override async Task<HttpResponseMessage> SendAsync(
            HttpRequestMessage request, CancellationToken ct)
        {
            if (Session.IsAuthenticated)
                request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", Session.Token);

            var response = await base.SendAsync(request, ct);

            // токен недействителен, а это не сам запрос логина
            if (response.StatusCode == HttpStatusCode.Unauthorized
                && request.RequestUri?.AbsolutePath.EndsWith("/auth/login") != true)
            {
                Session.Clear();   // MainWindow вернёт на LoginPage
            }
            return response;
        }
    }
}
