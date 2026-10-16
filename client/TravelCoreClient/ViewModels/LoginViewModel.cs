using System;
using System.Collections.Generic;
using System.Text;
using System.Windows.Input;
using TravelCoreClient.Commands;
using TravelCoreClient.Services;

namespace TravelCoreClient.ViewModels
{
    public class LoginViewModel : ViewModelBase
    {
        private string _username = "";
        private string _password = "";
        private string? _errorMessage;
        private bool _isBusy;

        public string Username
        {
            get => _username;
            set => Set(ref _username, value);
        }

        public string Password
        {
            get => _password;
            set => Set(ref _password, value);
        }

        public string? ErrorMessage
        {
            get => _errorMessage;
            private set => Set(ref _errorMessage, value);
        }

        public bool IsBusy
        {
            get => _isBusy;
            private set => Set(ref _isBusy, value);
        }

        public ICommand LoginCommand { get; }

        public LoginViewModel()
        {
            LoginCommand = new AsyncRelayCommand(_ => LoginAsync());
        }

        private async Task LoginAsync()
        {
            var username = Username.Trim();

            if (string.IsNullOrWhiteSpace(username) || string.IsNullOrEmpty(Password))
            {
                ErrorMessage = "Введите логин и пароль";
                return;
            }

            IsBusy = true;
            ErrorMessage = null;
            try
            {
                var (ok, error) = await AuthService.LoginAsync(username, Password);
                if (!ok) ErrorMessage = error;
                // при успехе MainWindow сам покажет главную по Session.Changed
            }
            catch (Exception ex)
            {
                ErrorMessage = ApiErrors.Describe(ex);
            }
            finally
            {
                IsBusy = false;
            }
        }
    }
}
