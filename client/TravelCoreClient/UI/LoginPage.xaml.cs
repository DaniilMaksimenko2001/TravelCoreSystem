using System;
using System.Collections.Generic;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Navigation;
using System.Windows.Shapes;
using TravelCoreClient.ViewModels;

namespace TravelCoreClient
{
    public partial class LoginPage : Page
    {
        public LoginPage()
        {
            InitializeComponent();

            var vm = new LoginViewModel();
            DataContext = vm;

            // PasswordBox нельзя забиндить, поэтому передаём пароль вручную
            PasswordBox.PasswordChanged += (_, _) => vm.Password = PasswordBox.Password;
        }
    }
}
